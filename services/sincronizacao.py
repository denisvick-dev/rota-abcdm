"""Sincronização automática da base diária (base operacional do Monitoria).

Espelha o fluxo do Monitoria: baixa a planilha master da nuvem (URL em
``st.secrets``, chave ``planilha_master.url``), lê com ``load_activities``,
guarda em ``st.session_state`` e em cache CSV local
(``data/base_sincronizada.csv``) para fallback offline. Sem URL configurada,
nada é baixado e as páginas usam o upload manual da sidebar.
"""

from __future__ import annotations

import os
import time
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile

import pandas as pd
import requests
import streamlit as st
from openpyxl.utils.exceptions import InvalidFileException

from components.sidebar import render_team_filters
from services.base_diaria import (
    REQUIRED_COLUMNS,
    BaseDiariaPreparada,
    add_team_metadata,
    filter_activities,
    load_activities,
    load_asset_snapshot,
    prepare_activities,
)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
CACHE_FILE = DATA_DIR / "base_sincronizada.csv"
AUTO_REFRESH_SECONDS = 60
SESSION_KEY = "base_diaria_df"
SESSION_TS_KEY = "base_diaria_sync_ts"
SESSION_FONTE_KEY = "base_diaria_fonte"
_REFRESH_KEY = "last_refresh"


class ArquivoSincronizado:
    """Espelha o upload (``name``/``getvalue``) para a base sincronizada."""

    def __init__(self, df: pd.DataFrame, name: str) -> None:
        self._df = df
        self.name = name

    def getvalue(self) -> bytes:
        return self._df.to_csv(index=False).encode("utf-8-sig")


def url_planilha_master() -> str:
    """URL da planilha master em secrets (``planilha_master.url``), se houver."""
    if os.environ.get("ABCDM_SEM_SINCRONIZACAO"):
        return ""
    try:
        secrets = st.secrets
        try:
            valor = secrets["planilha_master"]["url"]
        except Exception:
            valor = secrets.get("PLANILHA_MESTRA_URL", "")
        return str(valor or "").strip()
    except Exception:
        return ""


def fonte_base_sincronizada() -> str:
    """Fonte atual da base sincronizada (nuvem ou cache local)."""
    return str(st.session_state.get(SESSION_FONTE_KEY, ""))


def _ler_conteudo_sync(conteudo: bytes) -> pd.DataFrame:
    """Lê o conteúdo baixado; em Excel, prefere a aba ROTA (como o Monitoria)."""
    if conteudo[:2] == b"PK":
        folha: str | None = None
        try:
            from openpyxl import load_workbook

            workbook = load_workbook(
                BytesIO(conteudo), read_only=True, data_only=True
            )
            try:
                if "ROTA" in workbook.sheetnames:
                    folha = "ROTA"
            finally:
                workbook.close()
        except Exception:
            folha = None
        return load_activities(conteudo, "planilha_master.xlsx", sheet_name=folha)
    return load_activities(conteudo, "planilha_master.csv")


def sincronizar_base_master(force: bool = False) -> pd.DataFrame | None:
    """Baixa (se configurada) e cacheia a base; devolve o df atual ou None."""
    agora = time.time()
    em_cache = st.session_state.get(SESSION_KEY)
    ultimo = float(st.session_state.get(SESSION_TS_KEY, 0.0) or 0.0)
    url = url_planilha_master()
    if url and (force or em_cache is None or agora - ultimo > AUTO_REFRESH_SECONDS):
        try:
            resposta = requests.get(
                url, headers={"User-Agent": "Mozilla/5.0"}, timeout=30
            )
            if resposta.status_code == 200 and resposta.content:
                df = _ler_conteudo_sync(resposta.content)
                if not set(REQUIRED_COLUMNS).issubset(df.columns):
                    raise ValueError("Planilha master sem as colunas da base diária.")
                st.session_state[SESSION_KEY] = df
                st.session_state[SESSION_TS_KEY] = agora
                st.session_state[SESSION_FONTE_KEY] = "Planilha master (nuvem)"
                try:
                    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
                    df.to_csv(CACHE_FILE, index=False)
                except OSError:
                    pass
                return df
        except Exception:
            pass
    if em_cache is not None:
        return em_cache
    if CACHE_FILE.is_file():
        try:
            df = pd.read_csv(CACHE_FILE)
        except Exception:
            return None
        st.session_state[SESSION_KEY] = df
        st.session_state[SESSION_FONTE_KEY] = "Cache local"
        return df
    return None


def verificar_auto_refresh() -> None:
    """Auto-refresh estilo TV do Monitoria: rerun a cada 60 segundos."""
    agora = time.time()
    ultimo = float(st.session_state.get(_REFRESH_KEY, 0.0) or 0.0)
    if ultimo == 0.0:
        st.session_state[_REFRESH_KEY] = agora
    elif agora - ultimo > AUTO_REFRESH_SECONDS:
        st.session_state[_REFRESH_KEY] = agora
        st.rerun()


def _preparar(
    df: pd.DataFrame, source_name: str, uploaded_file
) -> BaseDiariaPreparada:
    missing_columns = [column for column in REQUIRED_COLUMNS if column not in df]
    if missing_columns:
        st.error(
            "O arquivo não contém todas as colunas necessárias para o painel: "
            + ", ".join(missing_columns)
        )
        st.stop()

    prepared = prepare_activities(df)
    team_assets = load_asset_snapshot()
    data = add_team_metadata(prepared.data, team_assets)
    team_selections = render_team_filters(data, team_assets is not None)
    filtrada = filter_activities(data, team_selections, "", [])

    return BaseDiariaPreparada(
        uploaded_file=uploaded_file,
        source_name=source_name,
        data=data,
        contract_column=prepared.contract_column,
        baixa_column=prepared.baixa_column,
        filtrada=filtrada,
        selecoes_equipe=dict(team_selections),
        contratos_vazios_removidos=prepared.removed_empty_contracts,
    )


def obter_contexto_base(uploaded_file=None) -> BaseDiariaPreparada | None:
    """Upload manual > sincronização/cache > None (a página mostra o aviso)."""
    if uploaded_file is not None:
        try:
            df = load_activities(uploaded_file.getvalue(), uploaded_file.name)
        except (
            UnicodeDecodeError,
            pd.errors.ParserError,
            pd.errors.EmptyDataError,
            InvalidFileException,
            BadZipFile,
            ValueError,
        ) as error:
            st.error(f"Não foi possível interpretar o arquivo enviado: {error}")
            st.stop()
        return _preparar(df, uploaded_file.name, uploaded_file)

    df = sincronizar_base_master()
    if df is None:
        return None
    fonte = fonte_base_sincronizada() or "Base sincronizada"
    arquivo = ArquivoSincronizado(df, fonte)
    return _preparar(df, fonte, arquivo)

"""Estrutura comum das páginas: abertura, carga da base e linha de contexto."""

from __future__ import annotations

from zipfile import BadZipFile

import pandas as pd
import streamlit as st
from openpyxl.utils.exceptions import InvalidFileException

from components.componentes import injetar_style_css, render_cabecalho
from components.sidebar import render_filtros, render_menu, render_upload
from services.atividades import entity_set, format_integer
from services.base_diaria import (
    BaseDiaria,
    add_team_metadata,
    filter_activities,
    load_activities,
    load_asset_snapshot,
    prepare_activities,
)
from services.ordens import FORA_DA_ROTA, classificar_resultado, preparar_ordens
from services.sincronizacao import (
    AUTO_REFRESH_SECONDS,
    colunas_minimas_ok,
    sincronizacao_configurada,
    sincronizar_base_master,
)

MENSAGEM_SEM_BASE = "Carregue um arquivo CSV, XLSX ou XLSM pela barra lateral para ver os dados."


def iniciar_pagina(titulo: str, subtitulo: str, icone: str) -> None:
    """Abertura padrão: configuração, estilo, menu e cabeçalho."""
    st.set_page_config(page_title=f"{titulo} · Painel ABCDM", page_icon=icone, layout="wide")
    injetar_style_css()
    render_menu()
    render_cabecalho(titulo, subtitulo)


# ── Base compartilhada ─────────────────────────────────────────────────────


@st.cache_data(ttl=600, max_entries=4, show_spinner="Lendo o arquivo…")
def _ler_arquivo(conteudo: bytes, nome: str) -> pd.DataFrame:
    return load_activities(conteudo, nome)


def _abrir_arquivo(conteudo: bytes, nome: str) -> pd.DataFrame:
    try:
        tabela = _ler_arquivo(conteudo, nome)
    except (ValueError, BadZipFile, InvalidFileException) as erro:
        st.error(f"Não foi possível ler o arquivo enviado: {erro}")
        st.stop()
    if not colunas_minimas_ok(tabela):
        st.error(
            "O arquivo não tem as colunas mínimas (status da atividade e contrato). "
            "Encontradas: " + ", ".join(map(str, tabela.columns[:12]))
        )
        st.stop()
    return tabela


def _ordenar_datas(valores: set[str]) -> list[str]:
    """Datas brasileiras ou ISO em ordem cronológica; ilegíveis vêm primeiro."""

    def chave(valor: str) -> pd.Timestamp:
        data = pd.to_datetime(valor, format="ISO8601", errors="coerce")
        if pd.isna(data):
            data = pd.to_datetime(valor, dayfirst=True, errors="coerce")
        return pd.Timestamp.min if pd.isna(data) else data

    return sorted(valores, key=chave)


def carregar_base() -> BaseDiaria | None:
    """Arquivo enviado > planilha sincronizada > ``None``.

    Todas as páginas passam por aqui; por isso usam o mesmo arquivo, os mesmos
    filtros e a mesma classificação.
    """
    arquivo = render_upload()
    if arquivo is not None:
        tabela = _abrir_arquivo(arquivo.conteudo, arquivo.nome)
        fonte, atualizada_em = arquivo.nome, None
    else:
        estado = sincronizar_base_master()
        if estado.dados is None:
            return None
        tabela, fonte, atualizada_em = estado.dados, estado.fonte, estado.atualizada_em
        _vigiar_atualizacoes(estado.versao)

    preparada = prepare_activities(tabela)
    atividades = add_team_metadata(preparada.data, load_asset_snapshot())
    datas = _ordenar_datas(entity_set(atividades, "Data"))
    selecao = render_filtros(atividades, datas)
    filtradas = filter_activities(atividades, selecao).reset_index(drop=True)
    return BaseDiaria(
        fonte=fonte,
        atualizada_em=atualizada_em,
        datas=selecao.get("Data", datas),
        ordens=preparar_ordens(filtradas),
        linhas=len(filtradas),
        contratos_vazios=preparada.removed_empty_contracts,
        fora_da_rota=int(classificar_resultado(filtradas).eq(FORA_DA_ROTA).sum()),
    )


@st.fragment(run_every=AUTO_REFRESH_SECONDS)
def _vigiar_atualizacoes(versao_exibida: int) -> None:
    """Sincroniza em segundo plano e avisa quando a planilha mudou.

    A página não é recarregada sozinha, para não interromper quem está lendo.
    """
    estado = sincronizar_base_master()
    if estado.erro:
        st.caption(":orange[Nuvem indisponível: usando a última base salva.]", help=estado.erro)
    if estado.versao != versao_exibida:
        if st.button("A planilha mudou. Atualizar a tela", icon=":material/refresh:"):
            st.rerun(scope="app")


def base_ou_parar() -> BaseDiaria:
    """Base com O.S. para mostrar, ou uma mensagem clara e fim da página."""
    base = carregar_base()
    if base is None:
        _explicar_falta_de_base()
        st.stop()
    render_contexto(base)
    if base.ordens.empty:
        st.info("Nenhuma O.S. encontrada com os filtros escolhidos.")
        st.stop()
    return base


def _explicar_falta_de_base() -> None:
    st.info(MENSAGEM_SEM_BASE, icon=":material/upload_file:")
    if sincronizacao_configurada():
        st.warning(f"A planilha master não pôde ser baixada. {sincronizar_base_master().erro}")


def render_contexto(base: BaseDiaria) -> None:
    """Uma linha com arquivo, data e horário da base em uso."""
    partes = [f"Arquivo: {base.fonte}"]
    if base.datas:
        partes.append(
            base.datas[0] if len(base.datas) == 1 else f"{base.datas[0]} a {base.datas[-1]}"
        )
    if base.atualizada_em:
        partes.append(f"atualizada em {base.atualizada_em:%d/%m às %H:%M}")
    if base.fora_da_rota:
        partes.append(f"canceladas ou suspensas fora da conta: {format_integer(base.fora_da_rota)}")
    st.caption(" · ".join(partes))

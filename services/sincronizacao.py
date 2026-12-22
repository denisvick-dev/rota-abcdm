"""Sincronização automática da base diária (base operacional do Monitoria).

Espelha o fluxo do Monitoria: baixa a planilha master da nuvem (URL em
``st.secrets``, chave ``planilha_master.url``), lê com ``load_activities``,
guarda em ``st.session_state`` e em cache CSV local
(``data/base_sincronizada.csv``) para fallback offline. Sem URL configurada,
nada é baixado e as páginas usam o upload manual da sidebar.

Se o tenant tiver um app registrado no Microsoft Entra (secrets
``microsoft_graph.tenant_id``/``client_id``/``client_secret``, permissão de
aplicação ``Files.Read.All``), a planilha é baixada via Microsoft Graph com
token de aplicação — a “ligação” com a conta/tenant TOTALE. Nesse caminho, o
arquivo é localizado **por nome na pasta do OneDrive** da conta responsável
(``planilha_master.pasta_onedrive``/``arquivo_onedrive``; padrão: procurar
“Rota ABCDM” em “Área de Trabalho/Totale”, a pasta local
``C:\\Users\\<usuário>\\OneDrive - TOTALE TECNOLOGIA\\Área de Trabalho\\Totale``
vista da nuvem) e só depois pelo link compartilhado (``/shares``). O e-mail em
``planilha_master.conta_email`` identifica o responsável; ele **não** é a
credencial (nunca use a senha da conta Microsoft aqui).
"""

from __future__ import annotations

import base64
import os
import re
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
    BaseDiariaPreparada,
    add_team_metadata,
    filter_activities,
    find_column,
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
SESSION_ERRO_KEY = "base_diaria_sync_erro"
_REFRESH_KEY = "last_refresh"
_GRAPH_TOKEN_KEY = "ms_graph_token"
_GRAPH_TOKEN_EXP_KEY = "ms_graph_token_exp"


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


def google_drive_file_id() -> str:
    """ID do arquivo no Google Drive (secrets ou link configurado), se houver."""
    if os.environ.get("ABCDM_SEM_SINCRONIZACAO"):
        return ""
    explicito = _secrets_valor(
        "google_drive_file_id", secao="planilha_master"
    ) or _secrets_valor("file_id", secao="google_drive")
    if explicito:
        return explicito
    url = url_planilha_master()
    if "drive.google.com" not in url:
        return ""
    match = re.search(r"/file/d/([^/]+)", url) or re.search(r"[?&]id=([^&]+)", url)
    return match.group(1) if match else ""


def sincronizacao_configurada() -> bool:
    """Há alguma fonte de sincronização configurada (Drive ou URL)?"""
    return bool(url_planilha_master() or google_drive_file_id())


def _parece_html(conteudo: bytes) -> bool:
    """True se o conteúdo é uma página HTML (login/visualizador/confirmação).

    Tolera BOM e comentários iniciais (páginas de login da Microsoft começam
    com ``<!-- Copyright (C) Microsoft Corporation ... -->``).
    """
    prefixo = conteudo.lstrip(b"\xef\xbb\xbf \t\r\n").lower()[:4096]
    if prefixo.startswith((b"<!doctype", b"<html")):
        return True
    return prefixo.startswith(b"<!--") and any(
        marcador in prefixo for marcador in (b"<html", b"<!doctype", b"<head")
    )


def _secrets_valor(*chaves: str, secao: str | None = None) -> str:
    """Lê um valor de ``st.secrets`` (seção ou chave plana), sem quebrar fora do app."""
    try:
        secrets = st.secrets
        if secao:
            try:
                return str(secrets[secao].get(chaves[0], "") or "").strip()
            except Exception:
                return ""
        return str(secrets.get(chaves[0], "") or "").strip()
    except Exception:
        return ""


def conta_planilha_master() -> str:
    """Conta Microsoft responsável pela planilha (identificação, não credencial)."""
    return _secrets_valor("conta_email", secao="planilha_master") or _secrets_valor(
        "conta_email", secao="microsoft_graph"
    )


def _configuracao_microsoft_graph() -> dict[str, str]:
    """Credenciais do app Entra (Graph app-only) em secrets, se cadastradas."""
    config = {
        nome: _secrets_valor(nome, secao="microsoft_graph")
        or _secrets_valor(f"MICROSOFT_{nome.upper()}")
        for nome in ("tenant_id", "client_id", "client_secret")
    }
    return config


def _detalhe_erro_microsoft(resposta) -> str:
    """Extrai código/mensagem/correlação de um erro do Entra ID ou do Graph.

    O ID de correlação (``x-ms-request-id``/``correlation_id``) é o rastro que
    a Microsoft usa para investigar o erro — por isso ele entra no diagnóstico
    exibido na Home junto do código (ex.: ``AADSTS700016``) e da mensagem.
    """
    partes: list[str] = []
    try:
        payload = resposta.json() or {}
    except Exception:
        payload = {}
    if isinstance(payload, dict):
        erro = payload.get("error")
        if isinstance(erro, dict):
            codigo = str(erro.get("code") or "").strip()
            mensagem = " ".join(str(erro.get("message") or "").split())
            interno = erro.get("innerError") or {}
            correlacao = str(interno.get("request-id") or "").strip()
            if correlacao:
                partes.append(f"correlação {correlacao}")
        else:
            codigo = str(erro or payload.get("error_code") or "").strip()
            mensagem = " ".join(str(payload.get("error_description") or "").split())
            correlacao = str(payload.get("correlation_id") or "").strip()
            if correlacao:
                partes.append(f"correlação {correlacao}")
        if codigo:
            partes.append(codigo)
        if mensagem:
            partes.append(mensagem[:220])
    headers = getattr(resposta, "headers", {}) or {}
    try:
        request_id = headers.get("x-ms-request-id") or headers.get("client-request-id")
    except Exception:
        request_id = None
    if request_id and f"correlação {request_id}" not in partes:
        partes.append(f"correlação {request_id}")
    return " · ".join(partes)


def _token_microsoft_graph(config: dict[str, str]) -> tuple[str | None, str]:
    """Token de aplicação (client_credentials) do Microsoft Graph, com cache."""
    agora = time.time()
    em_cache = st.session_state.get(_GRAPH_TOKEN_KEY)
    expira_em = float(st.session_state.get(_GRAPH_TOKEN_EXP_KEY, 0.0) or 0.0)
    if em_cache and expira_em > agora + 60:
        return str(em_cache), ""
    resposta = requests.post(
        f"https://login.microsoftonline.com/{config['tenant_id']}/oauth2/v2.0/token",
        data={
            "client_id": config["client_id"],
            "client_secret": config["client_secret"],
            "scope": "https://graph.microsoft.com/.default",
            "grant_type": "client_credentials",
        },
        timeout=30,
    )
    if resposta.status_code != 200:
        detalhe = _detalhe_erro_microsoft(resposta)
        return None, (
            f"Token do Entra ID recusado (HTTP {resposta.status_code})"
            + (f": {detalhe}" if detalhe else ".")
        )
    payload = resposta.json()
    token = str(payload.get("access_token") or "")
    if not token:
        detalhe = _detalhe_erro_microsoft(resposta)
        return None, "Token do Entra ID sem access_token" + (
            f": {detalhe}" if detalhe else "."
        )
    try:
        validade = int(payload.get("expires_in", 3600))
    except (TypeError, ValueError):
        validade = 3600
    st.session_state[_GRAPH_TOKEN_KEY] = token
    st.session_state[_GRAPH_TOKEN_EXP_KEY] = agora + validade
    return token, ""


def pasta_onedrive_master() -> str:
    """Pasta do OneDrive onde fica o Rota ABCDM (relativa à raiz da conta)."""
    return (
        _secrets_valor("pasta_onedrive", secao="planilha_master")
        or "Área de Trabalho/Totale"
    )


def arquivo_onedrive_master() -> str:
    """Nome (ou trecho do nome) do arquivo da planilha no OneDrive."""
    return _secrets_valor("arquivo_onedrive", secao="planilha_master") or "Rota ABCDM"


def _baixar_via_caminho_onedrive(token: str) -> tuple[bytes | None, str]:
    """Localiza o arquivo na pasta do OneDrive da conta e baixa via Graph.

    Lista ``root:/{pasta}:/children`` do drive do usuário de
    ``planilha_master.conta_email``, escolhe o item cujo nome contém
    ``arquivo_onedrive`` (preferindo .xlsx/.xlsm) e baixa pela
    ``@microsoft.graph.downloadUrl`` retornada pelo Graph.
    """
    from urllib.parse import quote

    conta = conta_planilha_master()
    if not conta:
        return None, "planilha_master.conta_email vazio — sem a conta TOTALE do OneDrive."
    pasta = pasta_onedrive_master().strip("/")
    termo = arquivo_onedrive_master().strip().casefold()
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0",
    }
    caminho_url = (
        f"https://graph.microsoft.com/v1.0/users/{conta}"
        f"/drive/root:/{quote(pasta, safe='/')}:/children"
    )
    resposta = requests.get(
        caminho_url,
        headers=headers,
        params={"$select": "name,file,@microsoft.graph.downloadUrl,size", "$top": "200"},
        timeout=30,
    )
    if resposta.status_code != 200:
        detalhe = _detalhe_erro_microsoft(resposta)
        return None, (
            f"OneDrive: pasta '{pasta}' respondeu HTTP {resposta.status_code} "
            "(arquivo só local não sincronizado ou sem permissão Files.Read.All)"
            + (f": {detalhe}" if detalhe else ".")
        )
    itens = resposta.json().get("value") or []
    candidatos = [
        item
        for item in itens
        if item.get("file") and termo in str(item.get("name", "")).casefold()
    ]

    def _prioridade(item: dict) -> tuple[int, int, str]:
        nome = str(item.get("name", "")).casefold()
        exato = 0 if nome.rsplit(".", 1)[0] == termo else 1
        extensao = 0 if nome.endswith((".xlsx", ".xlsm")) else 1
        return (exato, extensao, nome)

    if not candidatos:
        encontrados = ", ".join(str(i.get("name", "?")) for i in itens[:8]) or "pasta vazia"
        return None, (
            f"OneDrive: nenhum arquivo '{arquivo_onedrive_master()}' em "
            f"'{pasta}' (encontrados: {encontrados})."
        )
    escolhido = sorted(candidatos, key=_prioridade)[0]
    download_url = str(escolhido.get("@microsoft.graph.downloadUrl") or "")
    if not download_url and escolhido.get("id"):
        detalhe = requests.get(
            f"https://graph.microsoft.com/v1.0/users/{conta}"
            f"/drive/items/{escolhido['id']}",
            headers=headers,
            params={"$select": "@microsoft.graph.downloadUrl,name"},
            timeout=30,
        )
        if detalhe.status_code == 200:
            download_url = str(
                detalhe.json().get("@microsoft.graph.downloadUrl") or ""
            )
    if not download_url:
        return None, "OneDrive: Graph não retornou a URL de download do arquivo."
    download = requests.get(download_url, timeout=60)
    if download.status_code == 200 and download.content:
        return download.content, ""
    detalhe_dl = _detalhe_erro_microsoft(download)
    return None, f"OneDrive: download respondeu HTTP {download.status_code}." + (
        f" {detalhe_dl}" if detalhe_dl else ""
    )


def _baixar_via_google_drive(file_id: str) -> tuple[bytes | None, str]:
    """Baixa o arquivo do Google Drive via ``uc?export=download``.

    Funciona com links públicos (“qualquer pessoa com o link”). Para arquivos
    grandes, tenta também ``confirm=t`` (intersticial antivírus); respostas
    HTML (login/permissão) são tratadas como erro claro.
    """
    erros: list[str] = []
    for params in (
        {"export": "download", "id": file_id},
        {"export": "download", "confirm": "t", "id": file_id},
    ):
        try:
            resposta = requests.get(
                "https://drive.google.com/uc",
                params=params,
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=60,
            )
        except Exception as error:
            erros.append(f"Google Drive: {type(error).__name__}: {error}")
            continue
        if resposta.status_code == 200 and resposta.content:
            if _parece_html(resposta.content):
                erros.append(
                    "Google Drive respondeu HTML (link sem permissão pública "
                    "— compartilhe como “qualquer pessoa com o link”)."
                )
                continue
            return resposta.content, ""
        erros.append(f"Google Drive respondeu HTTP {resposta.status_code}.")
    return None, " ".join(erros)


def _baixar_via_microsoft_graph(url: str, token: str) -> tuple[bytes | None, str]:
    """Baixa o arquivo do link compartilhado via Graph ``/shares``."""
    codificado = base64.urlsafe_b64encode(url.encode("utf-8")).decode().rstrip("=")
    resposta = requests.get(
        f"https://graph.microsoft.com/v1.0/shares/{codificado}/driveItem",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0",
        },
        params={"$select": "@microsoft.graph.downloadUrl,name,size"},
        timeout=30,
    )
    if resposta.status_code != 200:
        detalhe = _detalhe_erro_microsoft(resposta)
        return None, f"Microsoft Graph /shares respondeu HTTP {resposta.status_code}." + (
            f" {detalhe}" if detalhe else ""
        )
    download_url = str(resposta.json().get("@microsoft.graph.downloadUrl") or "")
    if not download_url:
        return None, "Microsoft Graph não retornou a URL de download do arquivo."
    download = requests.get(download_url, timeout=60)
    if download.status_code == 200 and download.content:
        return download.content, ""
    detalhe_dl = _detalhe_erro_microsoft(download)
    return None, f"Download do Graph respondeu HTTP {download.status_code}." + (
        f" {detalhe_dl}" if detalhe_dl else ""
    )


def _baixar_planilha_master(url: str) -> tuple[bytes | None, str, str]:
    """Baixa a planilha: Google Drive, Microsoft Graph ou URL direta.

    Retorna ``(conteúdo, fonte, erro)``; ``fonte`` é ``"google_drive"``,
    ``"microsoft_graph"`` ou ``"url_direta"`` (p/ status) e ``erro``
    descreve a falha quando o conteúdo é ``None``.
    """
    from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

    erros: list[str] = []
    drive_id = google_drive_file_id()
    if drive_id:
        conteudo_drive, erro_drive = _baixar_via_google_drive(drive_id)
        if conteudo_drive:
            return conteudo_drive, "google_drive", ""
        erros.append(erro_drive)
    config = _configuracao_microsoft_graph()
    if all(config.values()):
        try:
            token, erro_token = _token_microsoft_graph(config)
            if not token:
                erros.append(erro_token)
            if token:
                conteudo, erro_caminho = _baixar_via_caminho_onedrive(token)
                if conteudo:
                    return conteudo, "microsoft_graph", ""
                erros.append(erro_caminho)
                conteudo, erro_graph = _baixar_via_microsoft_graph(url, token)
                if conteudo:
                    return conteudo, "microsoft_graph", ""
                erros.append(erro_graph)
        except Exception as error:  # rede/DNS etc. no caminho Graph
            erros.append(f"Microsoft Graph: {type(error).__name__}: {error}")
    else:
        erros.append(
            "microsoft_graph.* vazio nos secrets — sem token TOTALE, "
            "links que exigem login não baixam."
        )

    candidatas = [url]
    parsed = urlparse(url)
    if "sharepoint.com" in (parsed.hostname or "") and "download" not in parse_qs(
        parsed.query
    ):
        query = dict(parse_qs(parsed.query))
        query["download"] = ["1"]
        candidatas.append(
            urlunparse(parsed._replace(query=urlencode(query, doseq=True)))
        )
    for candidata in candidatas:
        try:
            resposta = requests.get(
                candidata, headers={"User-Agent": "Mozilla/5.0"}, timeout=60
            )
            if resposta.status_code == 200 and resposta.content:
                return resposta.content, "url_direta", ""
            erros.append(
                f"URL direta respondeu HTTP {resposta.status_code} "
                "(link pode exigir login TOTALE)."
            )
        except Exception as error:
            erros.append(f"URL direta: {type(error).__name__}: {error}")
    return None, "", " ".join(erro for erro in erros if erro)


def aba_planilha_master() -> str:
    """Aba a ler da planilha master (``planilha_master.aba``); padrão: Base."""
    return _secrets_valor("aba", secao="planilha_master") or "Base"


def fonte_base_sincronizada() -> str:
    """Fonte atual da base sincronizada (nuvem ou cache local)."""
    return str(st.session_state.get(SESSION_FONTE_KEY, ""))


def ultimo_erro_sincronizacao() -> str:
    """Motivo da última falha de sincronização (diagnóstico p/ a Home)."""
    return str(st.session_state.get(SESSION_ERRO_KEY, "") or "")


def _colunas_minimas_ok(df: pd.DataFrame) -> bool:
    """Colunas mínimas p/ a sincronização (após o mapeamento do loader).

    Basta status + contrato: o preparo completa as demais canônicas
    (Recurso/Data/Cidade/horários) quando ausentes — é o caso do schema da
    aba Base do Rota ABCDM (Status/Monitor/Contrato*/Endereço Completo).
    """
    if "Status da Atividade" not in df.columns:
        return False
    return (
        find_column(list(df.columns), "contrato") is not None
        or "Número da WO" in df.columns
    )


def _ler_conteudo_sync_com_aba(conteudo: bytes) -> tuple[pd.DataFrame, str | None]:
    """Lê o conteúdo baixado e devolve ``(df, aba_utilizada)``.

    Em Excel, a prioridade é: aba configurada (``planilha_master.aba``),
    **Base** (aba do arquivo Rota ABCDM), ROTA (legado do Monitoria) e a
    primeira aba. Vence a primeira candidata com as colunas obrigatórias da
    base diária; sem nenhuma válida, devolve a primeira candidata lida (a
    validação seguinte barra o cache, como antes).
    """
    if _parece_html(conteudo):
        raise ValueError(
            "A resposta foi uma página HTML (login/visualizador), "
            "não a planilha — o link exige autenticação/confirmação "
            "(preencha microsoft_graph.*, use um link público do "
            "Google Drive ou faça upload manual)."
        )
    if conteudo[:2] != b"PK":
        return load_activities(conteudo, "planilha_master.csv"), None

    candidatas: list[str] = []
    try:
        from openpyxl import load_workbook

        workbook = load_workbook(BytesIO(conteudo), read_only=True, data_only=True)
        try:
            nomes = list(workbook.sheetnames)
        finally:
            workbook.close()
    except Exception:
        nomes = []
    if not nomes:
        return load_activities(conteudo, "planilha_master.xlsx"), None

    por_normalizado = {nome.strip().casefold(): nome for nome in nomes}

    def _adicionar(nome: str | None) -> None:
        if nome and nome not in candidatas:
            candidatas.append(nome)

    configurada = aba_planilha_master()
    _adicionar(por_normalizado.get(configurada.strip().casefold()))
    _adicionar(por_normalizado.get("base"))
    _adicionar(por_normalizado.get("rota"))
    _adicionar(nomes[0])

    primeiro: tuple[pd.DataFrame, str] | None = None
    for folha in candidatas:
        try:
            df = load_activities(conteudo, "planilha_master.xlsx", sheet_name=folha)
        except Exception:
            continue
        if primeiro is None:
            primeiro = (df, folha)
        if _colunas_minimas_ok(df):
            return df, folha
    if primeiro is not None:
        return primeiro
    return load_activities(conteudo, "planilha_master.xlsx"), None


def _ler_conteudo_sync(conteudo: bytes) -> pd.DataFrame:
    """Lê o conteúdo baixado (compatibilidade; ver ``_ler_conteudo_sync_com_aba``)."""
    return _ler_conteudo_sync_com_aba(conteudo)[0]


def sincronizar_base_master(force: bool = False) -> pd.DataFrame | None:
    """Baixa (se configurada) e cacheia a base; devolve o df atual ou None."""
    agora = time.time()
    em_cache = st.session_state.get(SESSION_KEY)
    ultimo = float(st.session_state.get(SESSION_TS_KEY, 0.0) or 0.0)
    url = url_planilha_master()
    configurada = bool(url or google_drive_file_id())
    if configurada and (
        force or em_cache is None or agora - ultimo > AUTO_REFRESH_SECONDS
    ):
        st.session_state[SESSION_ERRO_KEY] = ""
        try:
            conteudo, fonte_tipo, erro_download = _baixar_planilha_master(url)
            if not conteudo:
                st.session_state[SESSION_ERRO_KEY] = erro_download
            else:
                try:
                    df, folha = _ler_conteudo_sync_com_aba(conteudo)
                    if df.empty:
                        raise ValueError(
                            "a planilha foi baixada, mas a aba lida está vazia "
                            "(verifique planilha_master.aba/Base)."
                        )
                    if not _colunas_minimas_ok(df):
                        colunas_encontradas = ", ".join(str(c) for c in df.columns)
                        raise ValueError(
                            "a aba lida não tem as colunas mínimas "
                            "(status/contrato) da base diária "
                            f"(encontradas: {colunas_encontradas})."
                        )
                except Exception as error:
                    st.session_state[SESSION_ERRO_KEY] = (
                        f"Conteúdo baixado, mas inválido: {error}"
                    )
                else:
                    st.session_state[SESSION_KEY] = df
                    st.session_state[SESSION_TS_KEY] = agora
                    rotulo_aba = f"aba {folha}" if folha else "nuvem"
                    rotulo_fonte = {
                        "google_drive": "Google Drive",
                        "microsoft_graph": "Microsoft Graph",
                    }.get(fonte_tipo, "")
                    st.session_state[SESSION_FONTE_KEY] = (
                        f"Planilha master ({rotulo_aba} · {rotulo_fonte})"
                        if rotulo_fonte
                        else f"Planilha master ({rotulo_aba})"
                    )
                    try:
                        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
                        df.to_csv(CACHE_FILE, index=False)
                    except OSError:
                        pass
                    return df
        except Exception as error:
            st.session_state[SESSION_ERRO_KEY] = (
                f"Falha inesperada na sincronização: {type(error).__name__}: {error}"
            )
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
    if not _colunas_minimas_ok(df):
        st.error(
            "O arquivo não contém as colunas mínimas para o painel "
            "(status do atendimento e contrato). Encontradas: "
            + ", ".join(str(c) for c in df.columns[:12])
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

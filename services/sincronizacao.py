"""Sincronização automática da planilha master (arquivo Rota ABCDM, aba Base).

Fontes, na ordem de tentativa (configuradas em ``st.secrets``):

1. Google Drive (``planilha_master.google_drive_file_id``), por link público;
2. Microsoft Graph (``microsoft_graph.tenant_id/client_id/client_secret``, com
   ``Files.Read.All``): procura ``arquivo_onedrive`` em ``pasta_onedrive`` da
   conta ``planilha_master.conta_email`` e, depois, o link compartilhado;
3. URL direta (``planilha_master.url``).

O download é compartilhado e corre em segundo plano: um só a cada
:data:`AUTO_REFRESH_SECONDS` atende todas as sessões, mesmo quando falha, e
ninguém espera por ele para usar o painel. A última base válida fica em
``data/base_sincronizada.csv`` para quando a nuvem não responder.
"""

from __future__ import annotations

import base64
import hashlib
import os
import re
import time
import tomllib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from threading import Lock, Thread
from typing import NamedTuple
from urllib.parse import parse_qs, quote, urlencode, urlparse, urlunparse

import pandas as pd
import requests
import streamlit as st
from openpyxl import load_workbook

from services.atividades import find_column
from services.base_diaria import load_activities
from services.horario import FUSO, agora

CACHE_FILE = Path(__file__).resolve().parent.parent / "data" / "base_sincronizada.csv"
# Fonte da planilha em arquivo versionado: cobre o app publicado sem os secrets
# cadastrados no servidor. Não guarda credencial nenhuma.
CONFIG_FILE = Path(__file__).resolve().parent.parent / "data" / "base" / "planilha_master.toml"
AUTO_REFRESH_SECONDS = 120
# Limite para quem precisa esperar o download (primeira carga e "Atualizar agora").
ESPERA_SEGUNDOS = 30
ROTULOS_FONTE = {"google_drive": "Google Drive", "microsoft_graph": "Microsoft Graph"}
COPIA_LOCAL = "Última cópia salva"
# Fora de st.session_state: o download não pertence a nenhuma sessão.
_TOKEN_GRAPH: dict[str, tuple[str, float]] = {}


class BaseSincronizada(NamedTuple):
    """Retrato da planilha, trocado inteiro: nenhuma tela mistura duas versões."""

    dados: pd.DataFrame
    versao: int  # muda só quando o conteúdo da planilha muda
    fonte: str
    origem: str
    salva_em: datetime | None  # último "Salvar" na planilha; só o Excel informa
    conferida_em: datetime  # último download que deu certo

    @property
    def horario(self) -> datetime:
        """De quando são os números: o salvamento ou, sem ele, o download."""
        return self.salva_em or self.conferida_em


@dataclass
class EstadoSincronizacao:
    """Última base sincronizada, compartilhada por todas as sessões."""

    base: BaseSincronizada | None = None
    erro: str = ""
    tentativa_em: float = 0.0
    impressao: bytes = b""  # do último arquivo lido, para não reler o que não mudou
    download: Thread | None = field(default=None, repr=False)
    trava: Lock = field(default_factory=Lock, repr=False)

    @property
    def baixando(self) -> bool:
        return self.download is not None and self.download.is_alive()


def _versao_do_codigo() -> str:
    """Impressão dos módulos de ``services``.

    Entra na chave do cache: ao publicar uma versão nova do painel, a base lida
    pelo código anterior é descartada sem precisar reiniciar o app.
    """
    modulos = sorted(Path(__file__).parent.glob("*.py"))
    return hashlib.sha256(b"".join(modulo.read_bytes() for modulo in modulos)).hexdigest()


VERSAO_DO_CODIGO = _versao_do_codigo()


@st.cache_resource(show_spinner=False)
def _estado(versao_do_codigo: str) -> EstadoSincronizacao:
    return EstadoSincronizacao(base=_ler_cache_local())


def estado_sincronizacao() -> EstadoSincronizacao:
    return _estado(VERSAO_DO_CODIGO)


# ── Configuração (secrets) ─────────────────────────────────────────────────


def _secrets_valor(chave: str, secao: str | None = None) -> str:
    """Valor de ``st.secrets`` (na seção ou na raiz); vazio quando não existe."""
    try:
        origem = st.secrets[secao] if secao else st.secrets
        return str(origem.get(chave, "") or "").strip()
    except Exception:  # sem secrets.toml ou sem a seção
        return ""


def config_do_arquivo() -> dict[str, str]:
    """Conteúdo de :data:`CONFIG_FILE` (``{}`` quando o arquivo não existe).

    O arquivo é lido a cada chamada, e não cacheado, para valer na hora em que
    for editado — como acontece com os secrets.
    """
    if os.environ.get("ABCDM_SEM_SINCRONIZACAO"):
        return {}
    try:
        return tomllib.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError):
        return {}


def _valor_config(chave: str, secao: str = "planilha_master") -> str:
    """Configuração da fonte: ``st.secrets`` primeiro, depois o arquivo versionado.

    Só o que identifica a planilha fica no arquivo (``data/base/planilha_master.toml``);
    senhas e chaves continuam exclusivamente nos secrets. Assim o app publicado
    acha a planilha mesmo quando o servidor não tem a seção ``[planilha_master]``.
    """
    return (
        _secrets_valor(chave, secao=secao) or str(config_do_arquivo().get(chave, "") or "").strip()
    )


def url_planilha_master() -> str:
    """URL da planilha master (``planilha_master.url``), se houver."""
    if os.environ.get("ABCDM_SEM_SINCRONIZACAO"):
        return ""
    return _valor_config("url") or _secrets_valor("PLANILHA_MESTRA_URL")


def google_drive_file_id() -> str:
    """ID do arquivo no Google Drive (secrets, arquivo de config ou link), se houver."""
    if os.environ.get("ABCDM_SEM_SINCRONIZACAO"):
        return ""
    explicito = _valor_config("google_drive_file_id") or _secrets_valor(
        "file_id", secao="google_drive"
    )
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


def conta_planilha_master() -> str:
    """Conta Microsoft responsável pela planilha (identificação, não credencial)."""
    return _valor_config("conta_email") or _secrets_valor("conta_email", secao="microsoft_graph")


def _configuracao_microsoft_graph() -> dict[str, str]:
    """Credenciais do app Entra (Graph app-only) em secrets, se cadastradas."""
    return {
        nome: _secrets_valor(nome, secao="microsoft_graph")
        or _secrets_valor(f"MICROSOFT_{nome.upper()}")
        for nome in ("tenant_id", "client_id", "client_secret")
    }


def _detalhe_erro_microsoft(resposta) -> str:
    """Extrai código/mensagem/correlação de um erro do Entra ID ou do Graph.

    O ID de correlação (``x-ms-request-id``/``correlation_id``) é o rastro que
    a Microsoft usa para investigar o erro — por isso ele entra no diagnóstico
    exibido no painel junto do código (ex.: ``AADSTS700016``) e da mensagem.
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
    instante = time.time()
    em_cache, expira_em = _TOKEN_GRAPH.get(config["client_id"], ("", 0.0))
    if em_cache and expira_em > instante + 60:
        return em_cache, ""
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
        return None, "Token do Entra ID sem access_token" + (f": {detalhe}" if detalhe else ".")
    try:
        validade = int(payload.get("expires_in", 3600))
    except (TypeError, ValueError):
        validade = 3600
    _TOKEN_GRAPH[config["client_id"]] = (token, instante + validade)
    return token, ""


def pasta_onedrive_master() -> str:
    """Pasta do OneDrive onde fica o Rota ABCDM (relativa à raiz da conta)."""
    return _valor_config("pasta_onedrive") or "Área de Trabalho/Totale"


def arquivo_onedrive_master() -> str:
    """Nome (ou trecho do nome) do arquivo da planilha no OneDrive."""
    return _valor_config("arquivo_onedrive") or "Rota ABCDM"


def _baixar_via_caminho_onedrive(token: str) -> tuple[bytes | None, str]:
    """Localiza o arquivo na pasta do OneDrive da conta e baixa via Graph.

    Lista ``root:/{pasta}:/children`` do drive do usuário de
    ``planilha_master.conta_email``, escolhe o item cujo nome contém
    ``arquivo_onedrive`` (preferindo .xlsx/.xlsm) e baixa pela
    ``@microsoft.graph.downloadUrl`` retornada pelo Graph.
    """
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
        item for item in itens if item.get("file") and termo in str(item.get("name", "")).casefold()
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
            f"https://graph.microsoft.com/v1.0/users/{conta}/drive/items/{escolhido['id']}",
            headers=headers,
            params={"$select": "@microsoft.graph.downloadUrl,name"},
            timeout=30,
        )
        if detalhe.status_code == 200:
            download_url = str(detalhe.json().get("@microsoft.graph.downloadUrl") or "")
    if not download_url:
        return None, "OneDrive: Graph não retornou a URL de download do arquivo."
    download = requests.get(download_url, timeout=60)
    if download.status_code == 200 and download.content:
        return download.content, ""
    detalhe_dl = _detalhe_erro_microsoft(download)
    return None, f"OneDrive: download respondeu HTTP {download.status_code}." + (
        f" {detalhe_dl}" if detalhe_dl else ""
    )


def _mensagem_da_pagina_html(conteudo: bytes) -> str:
    """Trecho legível da página que o Drive devolveu em vez do arquivo.

    Ajuda a separar link sem permissão de cota de downloads esgotada: só o texto
    da página diz qual dos dois foi.
    """
    try:
        texto = re.sub(rb"<[^>]+>", b" ", conteudo[:20000]).decode("utf-8", "ignore")
    except Exception:
        return ""
    return " ".join(texto.split())[:220]


def _baixar_via_google_drive(file_id: str) -> tuple[bytes | None, str]:
    """Baixa o arquivo do Google Drive por link público.

    Funciona com links públicos (“qualquer pessoa com o link”). Tenta o
    endereço clássico (``uc?export=download``), a variante com ``confirm=t``
    (intersticial antivírus) e o ``drive.usercontent.google.com``, que é o que o
    Drive usa hoje para arquivos grandes. Respostas HTML (login/permissão/cota)
    são tratadas como erro claro, com o texto da página quando houver.
    """
    erros: list[str] = []
    tentativas = (
        ("https://drive.google.com/uc", {"export": "download", "id": file_id}),
        ("https://drive.google.com/uc", {"export": "download", "confirm": "t", "id": file_id}),
        (
            "https://drive.usercontent.google.com/download",
            {"export": "download", "confirm": "t", "id": file_id},
        ),
    )
    for endereco, params in tentativas:
        try:
            resposta = requests.get(
                endereco,
                params=params,
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=60,
            )
        except Exception as error:
            erros.append(f"Google Drive: {type(error).__name__}: {error}")
            continue
        if resposta.status_code == 200 and resposta.content:
            if _parece_html(resposta.content):
                pagina = _mensagem_da_pagina_html(resposta.content)
                erros.append(
                    "Google Drive respondeu HTML (link sem permissão pública "
                    "— compartilhe como “qualquer pessoa com o link” — ou limite "
                    "de downloads do arquivo atingido)." + (f" Página: {pagina}" if pagina else "")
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
                if url:
                    conteudo, erro_graph = _baixar_via_microsoft_graph(url, token)
                    if conteudo:
                        return conteudo, "microsoft_graph", ""
                    erros.append(erro_graph)
        except Exception as error:  # rede/DNS etc. no caminho Graph
            erros.append(f"Microsoft Graph: {type(error).__name__}: {error}")
    elif url:
        erros.append(
            "microsoft_graph.* vazio nos secrets — sem token TOTALE, "
            "links que exigem login não baixam."
        )

    candidatas = [url] if url else []
    parsed = urlparse(url)
    if "sharepoint.com" in (parsed.hostname or "") and "download" not in parse_qs(parsed.query):
        query = dict(parse_qs(parsed.query))
        query["download"] = ["1"]
        candidatas.append(urlunparse(parsed._replace(query=urlencode(query, doseq=True))))
    for candidata in candidatas:
        try:
            resposta = requests.get(candidata, headers={"User-Agent": "Mozilla/5.0"}, timeout=60)
            if resposta.status_code == 200 and resposta.content:
                return resposta.content, "url_direta", ""
            erros.append(
                f"URL direta respondeu HTTP {resposta.status_code} (link pode exigir login TOTALE)."
            )
        except Exception as error:
            erros.append(f"URL direta: {type(error).__name__}: {error}")
    return None, "", " ".join(erro for erro in erros if erro)


def aba_planilha_master() -> str:
    """Aba a ler da planilha master (``planilha_master.aba``); padrão: Base."""
    return _valor_config("aba") or "Base"


# ── Leitura e cache ────────────────────────────────────────────────────────


def colunas_minimas_ok(df: pd.DataFrame) -> bool:
    """Colunas mínimas p/ a sincronização (após o mapeamento do loader).

    Basta status + contrato: o preparo completa as demais canônicas
    (Recurso/Data/Cidade/horários) quando ausentes — é o caso do schema da
    aba Base do Rota ABCDM (Status/Monitor/Contrato*/Endereço Completo).
    """
    if "Status da Atividade" not in df.columns:
        return False
    return find_column(list(df.columns), "contrato") is not None or "Número da WO" in df.columns


def _ler_planilha(conteudo: bytes) -> tuple[pd.DataFrame, str | None]:
    """Lê o conteúdo baixado e devolve ``(dados, aba)``.

    Em Excel, tenta a aba configurada, **Base**, **ROTA** e a primeira. Vence a
    primeira com as colunas mínimas; sem nenhuma, devolve a primeira lida (quem
    chama valida e explica o que faltou).
    """
    if _parece_html(conteudo):
        raise ValueError(
            "A resposta foi uma página HTML (login/visualizador), não a planilha. "
            "Use um link público do Google Drive, preencha microsoft_graph.* ou "
            "envie o arquivo pela barra lateral."
        )
    if conteudo[:2] != b"PK":
        return load_activities(conteudo, "planilha_master.csv"), None

    workbook = load_workbook(BytesIO(conteudo), read_only=True)
    abas = list(workbook.sheetnames)
    workbook.close()
    por_nome = {aba.strip().casefold(): aba for aba in abas}
    preferidas = (aba_planilha_master().strip().casefold(), "base", "rota")
    candidatas = dict.fromkeys([*(por_nome[n] for n in preferidas if n in por_nome), abas[0]])

    lidas: list[tuple[pd.DataFrame, str]] = []
    for aba in candidatas:
        try:
            dados = load_activities(conteudo, "planilha_master.xlsx", sheet_name=aba)
        except ValueError:  # aba só com gráfico, por exemplo
            continue
        if colunas_minimas_ok(dados):
            return dados, aba
        lidas.append((dados, aba))
    if not lidas:
        raise ValueError("nenhuma aba da planilha pôde ser lida.")
    return lidas[0]


def _validar(dados: pd.DataFrame) -> None:
    if dados.empty:
        raise ValueError("a aba lida está vazia (verifique planilha_master.aba).")
    if not colunas_minimas_ok(dados):
        raise ValueError(
            "a aba lida não tem as colunas mínimas (status/contrato) da base diária "
            f"(encontradas: {', '.join(map(str, dados.columns))})."
        )


def _quando_foi_salva(conteudo: bytes) -> datetime | None:
    """Horário do último "Salvar" (o Excel grava em UTC), se o arquivo informar."""
    if conteudo[:2] != b"PK":
        return None
    try:
        salva_em = load_workbook(BytesIO(conteudo), read_only=True).properties.modified
    except Exception:  # propriedades ilegíveis não invalidam os dados
        return None
    return salva_em.replace(tzinfo=UTC).astimezone(FUSO) if salva_em else None


def _baixar_e_guardar(estado: EstadoSincronizacao) -> None:
    """Publica em ``estado`` a planilha da nuvem ou o motivo da falha."""
    with estado.trava:
        try:
            conteudo, fonte, erro = _baixar_planilha_master(url_planilha_master())
        except Exception as falha:  # rede, DNS, secrets: a página segue com a base que tem
            estado.erro = f"Falha na sincronização: {type(falha).__name__}: {falha}"
            return
        if not conteudo:
            estado.erro = erro or "A planilha não respondeu."
            return

        anterior = estado.base
        impressao = hashlib.sha256(aba_planilha_master().encode() + conteudo).digest()
        if anterior is not None and impressao == estado.impressao:
            estado.base = anterior._replace(conferida_em=agora())
            estado.erro = ""
            return
        try:
            dados, aba = _ler_planilha(conteudo)
            _validar(dados)
        except Exception as falha:
            estado.erro = f"Conteúdo baixado, mas inválido: {falha}"
            return

        # Salvar sem mexer na aba lida muda o arquivo, não os números da tela.
        mudou = anterior is None or not dados.equals(anterior.dados)
        estado.base = BaseSincronizada(
            dados=dados if mudou else anterior.dados,
            versao=(anterior.versao if anterior else 0) + int(mudou),
            fonte=f"Planilha master, aba {aba}" if aba else "Planilha master",
            origem=ROTULOS_FONTE.get(fonte, ""),
            salva_em=_quando_foi_salva(conteudo),
            conferida_em=agora(),
        )
        estado.impressao = impressao
        estado.erro = ""
        try:
            CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
            dados.to_csv(CACHE_FILE, index=False)
        except OSError:
            pass  # sem permissão de escrita, só o cache em memória


def _ler_cache_local() -> BaseSincronizada | None:
    """Última base salva em disco, sempre como texto (mantém zeros)."""
    try:
        dados = load_activities(CACHE_FILE.read_bytes(), CACHE_FILE.name)
        salvo_em = datetime.fromtimestamp(CACHE_FILE.stat().st_mtime, FUSO)
    except (OSError, ValueError):
        return None
    return BaseSincronizada(dados, 1, COPIA_LOCAL, "", None, salvo_em)


def sincronizar_base_master(force: bool = False) -> EstadoSincronizacao:
    """Devolve a base em memória e, se ela venceu, baixa outra em segundo plano.

    Só espera o download, até :data:`ESPERA_SEGUNDOS`, quem pediu (``force``) ou
    quem chega depois de uma pausa sem ninguém no painel, para não ver números
    de horas atrás.
    """
    estado = estado_sincronizacao()
    if not sincronizacao_configurada():
        return estado
    intervalo = time.time() - estado.tentativa_em
    if force or (intervalo >= AUTO_REFRESH_SECONDS and not estado.baixando):
        estado.tentativa_em = time.time()
        estado.download = Thread(target=_baixar_e_guardar, args=(estado,), daemon=True)
        estado.download.start()
    if estado.download and (force or estado.base is None or intervalo >= 2 * AUTO_REFRESH_SECONDS):
        estado.download.join(ESPERA_SEGUNDOS)
    return estado

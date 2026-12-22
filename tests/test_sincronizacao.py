"""Testes da sincronização com a Microsoft (Graph app-only + fallback direto)."""

import base64

import pytest
import streamlit as st

from services import sincronizacao

EMAIL = "denis.vick@TOTALTECNOLOGIA.onmicrosoft.com"
URL = "https://totale-my.sharepoint.com/pessoal/planilha.xlsx"
CHAVES_SESSAO = (
    sincronizacao._GRAPH_TOKEN_KEY,
    sincronizacao._GRAPH_TOKEN_EXP_KEY,
)


class RespostaFalsa:
    def __init__(self, status_code=200, content=b"", payload=None):
        self.status_code = status_code
        self.content = content
        self._payload = payload or {}

    def json(self):
        return self._payload


@pytest.fixture(autouse=True)
def _limpa_token():
    for chave in CHAVES_SESSAO:
        try:
            del st.session_state[chave]
        except Exception:
            pass
    yield
    for chave in CHAVES_SESSAO:
        try:
            del st.session_state[chave]
        except Exception:
            pass


def test_conta_responsavel_vem_dos_secrets(monkeypatch):
    monkeypatch.setattr(
        sincronizacao,
        "_secrets_valor",
        lambda chave, secao=None: EMAIL
        if chave == "conta_email" and secao == "planilha_master"
        else "",
    )
    assert sincronizacao.conta_planilha_master() == EMAIL


def test_baixa_via_microsoft_graph(monkeypatch):
    monkeypatch.setattr(
        sincronizacao,
        "_configuracao_microsoft_graph",
        lambda: {
            "tenant_id": "tenant-x",
            "client_id": "app-x",
            "client_secret": "segredo",
        },
    )
    chamadas = []

    def post_falso(url, data=None, timeout=None):
        chamadas.append(("post", url, data))
        return RespostaFalsa(payload={"access_token": "token-x", "expires_in": 3600})

    def get_falso(url, headers=None, params=None, timeout=None):
        chamadas.append(("get", url, headers, params))
        if "/shares/" in url:
            esperado = base64.urlsafe_b64encode(URL.encode()).decode().rstrip("=")
            assert esperado in url
            assert headers["Authorization"] == "Bearer token-x"
            return RespostaFalsa(
                payload={"@microsoft.graph.downloadUrl": "https://dl.exemplo/a.xlsx"}
            )
        assert url == "https://dl.exemplo/a.xlsx"
        assert not headers or "Authorization" not in headers
        return RespostaFalsa(content=b"PK\x03\x04conteudo")

    monkeypatch.setattr(sincronizacao.requests, "post", post_falso)
    monkeypatch.setattr(sincronizacao.requests, "get", get_falso)

    conteudo, via_graph = sincronizacao._baixar_planilha_master(URL)

    assert via_graph is True
    assert conteudo.startswith(b"PK")
    assert chamadas[0][0] == "post"
    assert "login.microsoftonline.com/tenant-x/oauth2/v2.0/token" in chamadas[0][1]
    assert chamadas[0][2]["grant_type"] == "client_credentials"


def test_sem_graph_usa_url_direta(monkeypatch):
    monkeypatch.setattr(
        sincronizacao,
        "_configuracao_microsoft_graph",
        lambda: {"tenant_id": "", "client_id": "", "client_secret": ""},
    )

    def get_falso(url, headers=None, params=None, timeout=None):
        assert url == URL
        return RespostaFalsa(content=b"conteudo,cru")

    monkeypatch.setattr(sincronizacao.requests, "get", get_falso)

    conteudo, via_graph = sincronizacao._baixar_planilha_master(URL)

    assert via_graph is False
    assert conteudo == b"conteudo,cru"


# --- seleção de aba da planilha master (Rota ABCDM: aba Base) ---

from io import BytesIO  # noqa: E402

from openpyxl import Workbook  # noqa: E402

from services.base_diaria import REQUIRED_COLUMNS  # noqa: E402


def _xlsx(abas: dict) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    for nome, linhas in abas.items():
        ws = wb.create_sheet(nome)
        for linha in linhas:
            ws.append(linha)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _linha_valida(recurso: str):
    return [recurso, "09/12/2026", "Concluída", "Rua A", "SBC", "08:00", "09:00", "Instalação", "WO1"]


def test_prefere_aba_base_sobre_rota_e_primeira(monkeypatch):
    monkeypatch.setattr(sincronizacao, "aba_planilha_master", lambda: "Base")
    conteudo = _xlsx(
        {
            "CONSULTIVO": [["ColunaErrada"], ["x"]],
            "ROTA": [REQUIRED_COLUMNS, _linha_valida("Rota")],
            "Base": [REQUIRED_COLUMNS, _linha_valida("Base")],
        }
    )
    df, folha = sincronizacao._ler_conteudo_sync_com_aba(conteudo)
    assert folha == "Base"
    assert df.iloc[0]["Recurso"] == "Base"


def test_base_sem_colunas_cai_para_rota(monkeypatch):
    monkeypatch.setattr(sincronizacao, "aba_planilha_master", lambda: "Base")
    conteudo = _xlsx(
        {
            "Base": [["Foo", "Bar"], ["1", "2"]],
            "ROTA": [REQUIRED_COLUMNS, _linha_valida("Rota")],
        }
    )
    df, folha = sincronizacao._ler_conteudo_sync_com_aba(conteudo)
    assert folha == "ROTA"
    assert df.iloc[0]["Recurso"] == "Rota"


def test_aba_configurada_tem_prioridade_sobre_base(monkeypatch):
    monkeypatch.setattr(sincronizacao, "aba_planilha_master", lambda: "ROTA")
    conteudo = _xlsx(
        {
            "Base": [REQUIRED_COLUMNS, _linha_valida("Base")],
            "ROTA": [REQUIRED_COLUMNS, _linha_valida("Rota")],
        }
    )
    df, folha = sincronizacao._ler_conteudo_sync_com_aba(conteudo)
    assert folha == "ROTA"
    assert df.iloc[0]["Recurso"] == "Rota"

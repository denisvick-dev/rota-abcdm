"""Testes da sincronização com a Microsoft (Graph app-only + fallback direto)."""

import base64
from io import BytesIO

import pandas as pd
import pytest
import streamlit as st
from openpyxl import Workbook

from services import sincronizacao
from services.base_diaria import REQUIRED_COLUMNS, add_team_metadata, prepare_activities
from services.ordens import preparar_ordens
from services.quebra import matriz_executiva, resumo_segmentos

EMAIL = "denis.vick@TOTALTECNOLOGIA.onmicrosoft.com"
URL = "https://totale-my.sharepoint.com/pessoal/planilha.xlsx"
CHAVES_SESSAO = (
    sincronizacao._GRAPH_TOKEN_KEY,
    sincronizacao._GRAPH_TOKEN_EXP_KEY,
)


class RespostaFalsa:
    def __init__(self, status_code=200, content=b"", payload=None, headers=None):
        self.status_code = status_code
        self.content = content
        self.headers = headers or {}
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
        lambda chave, secao=None: (
            EMAIL if chave == "conta_email" and secao == "planilha_master" else ""
        ),
    )
    assert sincronizacao.conta_planilha_master() == EMAIL


def test_baixa_via_microsoft_graph(monkeypatch):
    monkeypatch.setattr(sincronizacao, "google_drive_file_id", lambda: "")
    # Sem conta OneDrive configurada, o caminho pula a pasta e usa o /shares.
    monkeypatch.setattr(sincronizacao, "conta_planilha_master", lambda: "")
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

    conteudo, fonte, erro = sincronizacao._baixar_planilha_master(URL)

    assert fonte == "microsoft_graph"
    assert erro == ""
    assert conteudo.startswith(b"PK")
    assert chamadas[0][0] == "post"
    assert "login.microsoftonline.com/tenant-x/oauth2/v2.0/token" in chamadas[0][1]
    assert chamadas[0][2]["grant_type"] == "client_credentials"


def test_sem_graph_usa_url_direta(monkeypatch):
    monkeypatch.setattr(sincronizacao, "google_drive_file_id", lambda: "")
    monkeypatch.setattr(
        sincronizacao,
        "_configuracao_microsoft_graph",
        lambda: {"tenant_id": "", "client_id": "", "client_secret": ""},
    )

    def get_falso(url, headers=None, params=None, timeout=None):
        assert url == URL
        return RespostaFalsa(content=b"conteudo,cru")

    monkeypatch.setattr(sincronizacao.requests, "get", get_falso)

    conteudo, fonte, erro = sincronizacao._baixar_planilha_master(URL)

    assert fonte == "url_direta"
    assert erro == ""
    assert conteudo == b"conteudo,cru"


# --- seleção de aba da planilha master (Rota ABCDM: aba Base) ---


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
    return [
        recurso,
        "09/12/2026",
        "Concluída",
        "Rua A",
        "SBC",
        "08:00",
        "09:00",
        "Instalação",
        "WO1",
    ]


def test_prefere_aba_base_sobre_rota_e_primeira(monkeypatch):
    monkeypatch.setattr(sincronizacao, "aba_planilha_master", lambda: "Base")
    conteudo = _xlsx(
        {
            "CONSULTIVO": [["ColunaErrada"], ["x"]],
            "ROTA": [REQUIRED_COLUMNS, _linha_valida("Rota")],
            "Base": [REQUIRED_COLUMNS, _linha_valida("Base")],
        }
    )
    df, folha = sincronizacao._ler_planilha(conteudo)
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
    df, folha = sincronizacao._ler_planilha(conteudo)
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
    df, folha = sincronizacao._ler_planilha(conteudo)
    assert folha == "ROTA"
    assert df.iloc[0]["Recurso"] == "Rota"


def test_resposta_html_de_login_e_detectada():
    with pytest.raises(ValueError, match="página HTML"):
        sincronizacao._ler_planilha(b"<!DOCTYPE html><html>login</html>")
    with pytest.raises(ValueError, match="página HTML"):
        sincronizacao._ler_planilha(
            b"\xef\xbb\xbf<!-- Copyright (C) Microsoft Corporation. "
            b"All rights reserved. --><!DOCTYPE html><html>login</html>"
        )


def test_sincronizar_registra_o_erro_da_tentativa(monkeypatch, tmp_path):
    monkeypatch.setattr(sincronizacao, "url_planilha_master", lambda: URL)
    monkeypatch.setattr(
        sincronizacao,
        "_baixar_planilha_master",
        lambda url: (None, "", "URL direta respondeu HTTP 401 (link exige login)."),
    )
    monkeypatch.setattr(sincronizacao, "CACHE_FILE", tmp_path / "cache.csv")

    resultado = sincronizacao.sincronizar_base_master(force=True)

    assert resultado.dados is None
    assert "HTTP 401" in resultado.erro


def test_sincronizar_informa_colunas_minimas_e_encontradas(monkeypatch, tmp_path):
    conteudo = (
        "Recurso,Login do Técnico,Data,Status da Atividade,"
        "Concluiu Atividade,Motivo de Fechamento Externo\n"
        "Ana,ana,22/12/2026,Concluída,Sim,Concluída\n"
    ).encode("utf-8")
    monkeypatch.setattr(sincronizacao, "url_planilha_master", lambda: URL)
    monkeypatch.setattr(
        sincronizacao,
        "_baixar_planilha_master",
        lambda url: (conteudo, "url_direta", ""),
    )
    monkeypatch.setattr(sincronizacao, "CACHE_FILE", tmp_path / "cache.csv")

    resultado = sincronizacao.sincronizar_base_master(force=True)

    assert resultado.dados is None
    assert "colunas mínimas (status/contrato)" in resultado.erro
    assert "encontradas: Recurso, Login do Técnico, Data" in resultado.erro


# --- busca do Rota ABCDM por caminho na pasta do OneDrive ---


def _preparar_caminho_onedrive(monkeypatch, itens):
    monkeypatch.setattr(sincronizacao, "conta_planilha_master", lambda: EMAIL)
    monkeypatch.setattr(sincronizacao, "pasta_onedrive_master", lambda: "Área de Trabalho/Totale")
    monkeypatch.setattr(sincronizacao, "arquivo_onedrive_master", lambda: "Rota ABCDM")

    def get_falso(url, headers=None, params=None, timeout=None):
        if "/children" in url:
            assert "Totale" in url
            assert headers["Authorization"] == "Bearer token-x"
            return RespostaFalsa(payload={"value": itens})
        assert url == "https://dl.exemplo/rota.xlsx"
        return RespostaFalsa(content=b"PK\x03\x04rota")

    monkeypatch.setattr(sincronizacao.requests, "get", get_falso)


def test_baixa_pela_pasta_onedrive_antes_do_shares(monkeypatch):
    monkeypatch.setattr(sincronizacao, "google_drive_file_id", lambda: "")
    _preparar_caminho_onedrive(
        monkeypatch,
        [
            {"name": "leia-me.txt", "file": {}},
            {
                "name": "Rota ABCDM.xlsx",
                "file": {
                    "mimeType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                },
                "@microsoft.graph.downloadUrl": "https://dl.exemplo/rota.xlsx",
            },
        ],
    )
    monkeypatch.setattr(
        sincronizacao,
        "_configuracao_microsoft_graph",
        lambda: {"tenant_id": "t", "client_id": "c", "client_secret": "s"},
    )
    monkeypatch.setattr(
        sincronizacao.requests,
        "post",
        lambda url, data=None, timeout=None: RespostaFalsa(
            payload={"access_token": "token-x", "expires_in": 3600}
        ),
    )

    conteudo, fonte, erro = sincronizacao._baixar_planilha_master(URL)

    assert fonte == "microsoft_graph"
    assert erro == ""
    assert conteudo.startswith(b"PK")


def test_pasta_sem_o_arquivo_retorna_erro_claro(monkeypatch):
    _preparar_caminho_onedrive(monkeypatch, [{"name": "planilha antiga.xlsx", "file": {}}])

    conteudo, erro = sincronizacao._baixar_via_caminho_onedrive("token-x")

    assert conteudo is None
    assert "nenhum arquivo" in erro
    assert "Rota ABCDM" in erro
    assert "Área de Trabalho/Totale" in erro


def test_token_recusado_captura_codigo_e_correlacao(monkeypatch):
    monkeypatch.setattr(
        sincronizacao.requests,
        "post",
        lambda url, data=None, timeout=None: RespostaFalsa(
            status_code=400,
            payload={
                "error": "AADSTS700016",
                "error_description": (
                    "Application with identifier 'app-x' was not found in the directory. "
                    "Correlation ID user-tail"
                ),
                "correlation_id": "0f0f5ba2-909b-d000-9017-2a54d3c81779",
                "timestamp": "2026-12-22 17:21:48Z",
            },
            headers={"x-ms-request-id": "req-abc-123"},
        ),
    )

    token, erro = sincronizacao._token_microsoft_graph(
        {"tenant_id": "t", "client_id": "c", "client_secret": "s"}
    )

    assert token is None
    assert "AADSTS700016" in erro
    assert "0f0f5ba2-909b-d000-9017-2a54d3c81779" in erro
    assert "req-abc-123" in erro


def test_detalhe_erro_graph_inclui_request_id():
    resposta = RespostaFalsa(
        status_code=403,
        payload={
            "error": {
                "code": "AccessDenied",
                "message": "Access denied to the resource.",
                "innerError": {
                    "request-id": "req-graph-999",
                    "date": "2026-12-22T17:21:48Z",
                },
            }
        },
    )

    detalhe = sincronizacao._detalhe_erro_microsoft(resposta)

    assert "AccessDenied" in detalhe
    assert "req-graph-999" in detalhe


# --- fonte Google Drive ---


def test_baixa_via_google_drive_tem_prioridade(monkeypatch):
    monkeypatch.setattr(
        sincronizacao,
        "google_drive_file_id",
        lambda: "10u0rj07ZTrTR0h-WxAm2wLHZZiZhE8TB",
    )
    chamadas = []

    def get_falso(url, headers=None, params=None, timeout=None):
        chamadas.append((url, params))
        assert url == "https://drive.google.com/uc"
        assert params["export"] == "download"
        assert params["id"] == "10u0rj07ZTrTR0h-WxAm2wLHZZiZhE8TB"
        return RespostaFalsa(content=b"PK\x03\x04drive")

    monkeypatch.setattr(sincronizacao.requests, "get", get_falso)

    conteudo, fonte, erro = sincronizacao._baixar_planilha_master(URL)

    assert fonte == "google_drive"
    assert erro == ""
    assert conteudo.startswith(b"PK")
    assert len(chamadas) == 1


def test_google_drive_html_retorna_erro_claro(monkeypatch):
    monkeypatch.setattr(
        sincronizacao.requests,
        "get",
        lambda url, headers=None, params=None, timeout=None: RespostaFalsa(
            content=b"<!DOCTYPE html><html>login</html>"
        ),
    )

    conteudo, erro = sincronizacao._baixar_via_google_drive("qualquer-id")

    assert conteudo is None
    assert "Google Drive respondeu HTML" in erro


def test_file_id_extraido_da_url_do_drive(monkeypatch):
    monkeypatch.setattr(sincronizacao, "_secrets_valor", lambda *a, secao=None: "")
    monkeypatch.setattr(
        sincronizacao,
        "url_planilha_master",
        lambda: (
            "https://drive.google.com/file/d/10u0rj07ZTrTR0h-WxAm2wLHZZiZhE8TB/view?usp=drive_link"
        ),
    )

    assert sincronizacao.google_drive_file_id() == "10u0rj07ZTrTR0h-WxAm2wLHZZiZhE8TB"


def test_colunas_minimas_aceitam_schema_da_aba_base():
    df = pd.DataFrame(
        {
            "Status da Atividade": ["concluido"],
            "Contrato*": ["WO-1"],
        }
    )
    assert sincronizacao.colunas_minimas_ok(df) is True
    assert sincronizacao.colunas_minimas_ok(pd.DataFrame({"Foo": ["1"]})) is False


def test_le_aba_base_com_schema_alternativo(monkeypatch):
    monkeypatch.setattr(sincronizacao, "aba_planilha_master", lambda: "Base")
    conteudo = _xlsx(
        {
            "CONSULTIVO": [["Foo"], ["x"]],
            "Base": [
                [
                    "Status",
                    "Contrato*",
                    "Monitor",
                    "Status.2",
                    "Endereço Completo",
                ],
                ["Executada", "WO-9", "MAICON", "concluido", "RUA B, 10 - CENTRO"],
            ],
        }
    )
    df, folha = sincronizacao._ler_planilha(conteudo)
    assert folha == "Base"
    assert df.loc[0, "Monitor"] == "MAICON"
    assert "Recurso" not in df.columns
    assert df.loc[0, "Status da Atividade"] == "concluido"


def test_segmentos_e_contratos_com_o_layout_real_da_aba_base(aba_base):
    """Regressão: tudo saía em "Outros" e com 1 contrato.

    O painel lia "Tipo de Atividade" ("Normal") em vez de "Tipo Atividade" e
    tomava o marcador "Contrato*" (sempre 1) pelo número do contrato.
    """
    conteudo = _xlsx({"Base": [list(aba_base.columns), *aba_base.values.tolist()]})
    dados, aba = sincronizacao._ler_planilha(conteudo)
    assert aba == "Base"
    preparada = prepare_activities(dados)
    assert preparada.contract_column == "Contrato"
    ordens = preparar_ordens(add_team_metadata(preparada.data, None))

    segmentos = resumo_segmentos(ordens).set_index("Segmento")
    assert segmentos["O.S."].to_dict() == {
        "Novos Domicílios": 6,
        "PME": 2,
        "Migração": 4,
        "Outros": 7,
    }
    assert segmentos["Quebra"].to_dict() == pytest.approx(
        {"Novos Domicílios": 3 / 6, "PME": 1.0, "Migração": 1 / 4, "Outros": 0.0}
    )
    matriz = matriz_executiva(ordens).set_index("Monitor")
    assert matriz["Contratos"].to_dict() == {"M1": 3, "M2": 4, "TOTAL GERAL": 7}
    assert matriz.loc["TOTAL GERAL", "Quebra geral"] == pytest.approx(4 / 12)


# --- cache compartilhado ---


@pytest.fixture
def downloads(monkeypatch, tmp_path):
    """Troca a rede por um CSV fixo e conta quantas vezes ele foi baixado."""
    chamadas = []
    respostas = {"csv": "Contrato;Status da Atividade;CEP\n0012;pendente;09123000\n"}

    def baixar(url):
        chamadas.append(url)
        if respostas["csv"] is None:
            return None, "", "HTTP 500"
        return respostas["csv"].encode(), "url_direta", ""

    monkeypatch.setattr(sincronizacao, "url_planilha_master", lambda: URL)
    monkeypatch.setattr(sincronizacao, "_baixar_planilha_master", baixar)
    monkeypatch.setattr(sincronizacao, "CACHE_FILE", tmp_path / "cache.csv")
    return chamadas, respostas


def test_um_download_por_intervalo_para_todas_as_sessoes(downloads, monkeypatch):
    chamadas, _ = downloads
    assert sincronizacao.AUTO_REFRESH_SECONDS == 120
    for _ in range(4):
        sincronizacao.sincronizar_base_master()
    assert len(chamadas) == 1

    sincronizacao.sincronizar_base_master(force=True)
    assert len(chamadas) == 2

    agora = sincronizacao.time.time()
    monkeypatch.setattr(sincronizacao.time, "time", lambda: agora + 121)
    sincronizacao.sincronizar_base_master()
    assert len(chamadas) == 3


def test_falha_tambem_espera_o_intervalo_e_mantem_a_base(downloads):
    chamadas, respostas = downloads
    estado = sincronizacao.sincronizar_base_master()
    respostas["csv"] = None
    sincronizacao.sincronizar_base_master(force=True)
    sincronizacao.sincronizar_base_master()

    assert len(chamadas) == 2
    assert estado.erro == "HTTP 500"
    assert len(estado.dados) == 1


def test_versao_so_muda_quando_a_planilha_muda(downloads):
    _, respostas = downloads
    estado = sincronizacao.sincronizar_base_master()
    versao = estado.versao
    assert sincronizacao.sincronizar_base_master(force=True).versao == versao
    respostas["csv"] += "0013;pendente;09123000\n"
    assert sincronizacao.sincronizar_base_master(force=True).versao == versao + 1


def test_cache_em_disco_preserva_zeros_a_esquerda(downloads):
    _, respostas = downloads
    sincronizacao.sincronizar_base_master()
    respostas["csv"] = None
    sincronizacao.estado_sincronizacao.clear()

    estado = sincronizacao.sincronizar_base_master()

    assert estado.fonte == "Cache local"
    assert estado.dados.loc[0, ["Contrato", "CEP"]].tolist() == ["0012", "09123000"]
    assert estado.dados.loc[0, "Cidade"] == "Santo André"


def test_so_com_drive_a_falha_nao_tenta_url_vazia(monkeypatch):
    monkeypatch.setattr(sincronizacao, "google_drive_file_id", lambda: "id")
    monkeypatch.setattr(sincronizacao, "_baixar_via_google_drive", lambda _: (None, "Drive fora"))

    def rede(*args, **kwargs):
        raise AssertionError("não deveria acessar a rede")

    monkeypatch.setattr(sincronizacao.requests, "get", rede)
    assert sincronizacao._baixar_planilha_master("") == (None, "", "Drive fora")

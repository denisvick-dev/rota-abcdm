"""As páginas abertas de verdade: upload, filtros e navegação."""

from __future__ import annotations

from pathlib import Path

import pytest
from planilha_falsa import AbaFalsa, PlanilhaFalsa
from streamlit.testing.v1 import AppTest

from components import layout
from services import diario_bordo as diario
from services import sincronizacao
from services.horario import hoje

PROJETO = Path(__file__).resolve().parent.parent
AMOSTRA = (PROJETO / "data" / "exemplos" / "base_diaria_exemplo.csv").read_bytes()
INICIO = "streamlit_app.py"
VOLUMETRIA = "pages/2_Volumetria.py"
QUEBRA = "pages/3_Quebra.py"
PAINEIS = (INICIO, VOLUMETRIA, QUEBRA)

DUAS_DATAS = (
    "Número da WO;Contrato;Recurso;Monitor;Cidade;Data;Status da Atividade;Total;Improdutivo\n"
    "W1;C1;ANA;M1;Mauá;31/12/2026;concluído;4;1\n"
    "W2;C2;BIA;M2;Diadema;31/12/2026;não concluído;2;2\n"
    "W3;C3;ANA;M1;Mauá;01/01/2027;pendente;3;\n"
    "W4;C4;BIA;M2;Diadema;01/01/2027;concluído;1;0\n"
    "W5;C5;BIA;M2;Diadema;01/01/2027;cancelado;9;0\n"
).encode()


@pytest.fixture(autouse=True)
def _sem_nuvem(monkeypatch):
    monkeypatch.setenv("ABCDM_SEM_SINCRONIZACAO", "1")


def abrir(pagina: str = INICIO) -> AppTest:
    return AppTest.from_file(str(PROJETO / pagina), default_timeout=60).run()


def enviar(app: AppTest, conteudo: bytes, nome: str = "base.csv") -> AppTest:
    app.sidebar.file_uploader[0].set_value([(nome, conteudo, "text/csv")])
    return app.run()


def sem_erros(app: AppTest) -> None:
    assert [erro.value for erro in app.exception] == []
    assert [erro.value for erro in app.error] == []


def contexto(app: AppTest) -> str:
    return next(c.value for c in app.caption if c.value.startswith("Arquivo:"))


def indicadores(app: AppTest) -> dict[str, str]:
    return {metrica.label: metrica.value for metrica in app.metric}


@pytest.mark.parametrize("pagina", PAINEIS)
def test_sem_base_pede_o_arquivo(pagina):
    app = abrir(pagina)
    sem_erros(app)
    assert "Carregue um arquivo CSV, XLSX ou XLSM" in app.info[0].value
    assert not app.metric


def test_sem_fonte_configurada_diz_o_que_falta(monkeypatch):
    """Antes o painel publicado abria vazio, sem dizer que faltava configuração."""
    monkeypatch.delenv("ABCDM_SEM_SINCRONIZACAO", raising=False)
    monkeypatch.setattr(sincronizacao, "CONFIG_FILE", Path("/caminho/que/nao/existe.toml"))
    monkeypatch.setattr(sincronizacao, "_secrets_valor", lambda *a, secao=None: "")

    app = abrir()
    sem_erros(app)
    assert "Carregue um arquivo CSV, XLSX ou XLSM" in app.info[0].value
    aviso = next(w.value for w in app.warning if "planilha master" in w.value)
    assert "planilha_master.toml" in aviso
    assert "secrets.toml" in aviso


def test_planilha_do_repositorio_vale_quando_o_servidor_nao_tem_secrets(monkeypatch):
    """O link publicado não recebe os secrets locais; a fonte vem do repositório."""
    monkeypatch.delenv("ABCDM_SEM_SINCRONIZACAO", raising=False)
    monkeypatch.setattr(sincronizacao, "_secrets_valor", lambda *a, secao=None: "")
    monkeypatch.setattr(
        sincronizacao, "CONFIG_FILE", PROJETO / "data" / "base" / "planilha_master.toml"
    )
    monkeypatch.setattr(
        sincronizacao,
        "_baixar_planilha_master",
        lambda url: (DUAS_DATAS, "google_drive", ""),
    )

    app = abrir()
    sem_erros(app)
    assert app.metric
    assert indicadores(app)["O.S."] == "4"
    assert "Planilha master" in contexto(app)


def test_arquivo_enviado_vale_em_todas_as_paginas():
    app = enviar(abrir(), AMOSTRA, "Base Diária.csv")
    sem_erros(app)
    numeros = indicadores(app)
    for pagina in (VOLUMETRIA, QUEBRA):
        app.switch_page(pagina).run()
        sem_erros(app)
        assert "Base Diária.csv" in contexto(app)
        assert indicadores(app).get("Quebra", numeros["Quebra"]) == numeros["Quebra"]
        assert indicadores(app).get("O.S.", numeros["O.S."]) == numeros["O.S."]


def test_comeca_na_data_mais_recente_e_filtra():
    app = enviar(abrir(), DUAS_DATAS)
    sem_erros(app)
    # Ordem cronológica, não alfabética: 01/01/2027 vem depois de 31/12/2026.
    assert app.sidebar.selectbox[0].value == "01/01/2027"
    assert "canceladas ou suspensas fora da conta: 1" in contexto(app)
    assert indicadores(app)["O.S."] == "4"

    app.sidebar.selectbox[0].set_value("Todas as datas").run()
    assert "31/12/2026 a 01/01/2027" in contexto(app)
    assert indicadores(app) | {"Quebra": ""} == {
        "O.S.": "10",
        "Executadas": "4",
        "Pendentes": "3",
        "Não executadas": "3",
        "Quebra": "",
    }
    assert indicadores(app)["Quebra"] == "42,9%"

    app.sidebar.multiselect[0].set_value(["M1"]).run()
    sem_erros(app)
    assert indicadores(app)["Quebra"] == "25,0%"


def test_filtro_de_uma_base_nao_quebra_a_seguinte():
    app = enviar(abrir(), DUAS_DATAS)
    app.sidebar.multiselect[0].set_value(["M1"]).run()
    outra = DUAS_DATAS.replace(b"M1", b"M8").replace(b"M2", b"M9").replace(b"/2027", b"/2028")
    enviar(app, outra, "outra.csv")
    sem_erros(app)
    assert app.metric


def test_voltar_a_planilha_descarta_o_arquivo():
    app = enviar(abrir(), AMOSTRA)
    next(b for b in app.sidebar.button if "Voltar" in b.label).click().run()
    sem_erros(app)
    assert "Carregue" in app.info[0].value


@pytest.mark.parametrize(
    ("conteudo", "mensagem"),
    [(b"\x00\x01\x02", "Não foi possível ler"), (b"Foo;Bar\n1;2\n", "colunas mínimas")],
)
def test_arquivo_invalido_explica_o_motivo(conteudo, mensagem):
    app = enviar(abrir(), conteudo, "arquivo")
    assert [erro.value for erro in app.exception] == []
    assert mensagem in app.error[0].value


def test_resumo_do_whatsapp_abre():
    app = enviar(abrir(), AMOSTRA)
    next(b for b in app.button if "WhatsApp" in b.label).click().run()
    sem_erros(app)


def test_resumo_da_quebra_do_whatsapp_abre():
    app = enviar(abrir(QUEBRA), AMOSTRA)
    next(b for b in app.button if "WhatsApp" in b.label).click().run()
    sem_erros(app)


def test_tecnicos_montados_acompanham_o_filtro_ate_serem_informados():
    app = enviar(abrir(VOLUMETRIA), DUAS_DATAS)
    app.sidebar.multiselect[0].set_value(["M2"]).run()

    def montados() -> int:
        tabela = next(t.value for t in app.dataframe if "Equipe" in t.value)
        return int(tabela["Técnicos"].iloc[1])

    assert montados() == 1
    app.number_input[0].set_value(5).run()
    sem_erros(app)
    assert montados() == 5


# ── Planilha sincronizada ──────────────────────────────────────────────────


@pytest.fixture
def nuvem(monkeypatch) -> dict:
    """Planilha master falsa: o teste troca o CSV e o painel baixa de novo."""
    resposta = {"csv": DUAS_DATAS.decode()}

    def baixar(url):
        csv = resposta["csv"]
        return (csv.encode(), "google_drive", "") if csv else (None, "", "HTTP 500")

    monkeypatch.setattr(sincronizacao, "url_planilha_master", lambda: "https://exemplo/rota.csv")
    monkeypatch.setattr(sincronizacao, "_baixar_planilha_master", baixar)
    return resposta


def clicar(app: AppTest, rotulo: str) -> AppTest:
    return next(b for b in app.button if b.label == rotulo).click().run()


@pytest.mark.parametrize("pagina", PAINEIS)
def test_painel_diz_quando_a_planilha_foi_conferida(nuvem, pagina):
    app = abrir(pagina)
    sem_erros(app)
    linha = contexto(app)
    assert linha.startswith("Arquivo: Planilha master · ")
    assert "01/01/2027" in linha
    assert "conferida às" in linha
    assert "Atualizar agora" in [botao.label for botao in app.button]


def test_planilha_nova_muda_os_numeros_e_mantem_os_filtros(nuvem):
    app = abrir()
    app.sidebar.multiselect[0].set_value(["M1"]).run()
    assert indicadores(app)["Executadas"] == "0"
    assert not app.toast

    nuvem["csv"] = nuvem["csv"].replace("01/01/2027;pendente;3", "01/01/2027;concluído;3")
    clicar(app, "Atualizar agora")
    app.run()

    sem_erros(app)
    assert indicadores(app)["Executadas"] == "3"
    assert app.sidebar.multiselect[0].value == ["M1"]


def test_atualizar_agora_sempre_responde(nuvem):
    app = clicar(abrir(), "Atualizar agora")
    assert "não mudou" in app.toast[0].value

    nuvem["csv"] = ""
    clicar(app, "Atualizar agora")
    sem_erros(app)
    assert "não respondeu" in app.toast[0].value
    assert any("Sem resposta da planilha" in texto.value for texto in app.markdown)
    assert indicadores(app)["O.S."] == "4"


def test_primeira_carga_com_falha_se_recupera(nuvem):
    csv, nuvem["csv"] = nuvem["csv"], ""
    app = abrir()
    sem_erros(app)
    assert "HTTP 500" in app.warning[0].value

    nuvem["csv"] = csv
    clicar(app, "Atualizar agora")
    app.run()
    assert indicadores(app)["O.S."] == "4"


def test_base_de_outro_dia_fica_em_destaque(nuvem):
    nuvem["csv"] = nuvem["csv"].replace("/2026", "/2020").replace("/2027", "/2021")
    assert "**dados de 01/01/2021, não de hoje**" in contexto(abrir())
    sincronizacao._estado.clear()
    nuvem["csv"] = nuvem["csv"].replace("01/01/2021", f"{hoje():%Y-%m-%d} 00:00:00")
    linha = contexto(abrir())
    assert f"{hoje():%d/%m/%Y}" in linha  # data do Excel, sem a hora
    sincronizacao._estado.clear()
    nuvem["csv"] = "Contrato;Status da Atividade;Data\nC1;pendente;a definir\n"
    assert "não de hoje" not in contexto(abrir())
    assert "não de hoje" not in linha
    assert "00:00:00" not in linha


def test_janela_aberta_segura_a_atualizacao(nuvem):
    app = abrir()
    assert app.session_state[layout._JANELA_ABERTA] is False
    clicar(app, "Resumo para WhatsApp")
    assert app.session_state[layout._JANELA_ABERTA] is True
    app.run()
    assert app.session_state[layout._JANELA_ABERTA] is False


def test_janela_da_quebra_segura_a_atualizacao(nuvem):
    app = abrir(QUEBRA)
    assert app.session_state[layout._JANELA_ABERTA] is False
    clicar(app, "Resumo para WhatsApp")
    assert app.session_state[layout._JANELA_ABERTA] is True
    app.run()
    assert app.session_state[layout._JANELA_ABERTA] is False


# ── Diário de Bordo ────────────────────────────────────────────────────────


def test_diario_lanca_em_lote_sem_sobrescrever(monkeypatch):
    dias = diario.dias_do_mes(2026, 12)
    aba = AbaFalsa(
        "Dezembro 2026",
        [
            ["RE", "Técnico", "Monitor", *dias],
            ["1", "Ana", "M1", "FALTA", *[""] * 30],
            ["1", "Bia", "M2", *[""] * 31],
        ],
    )
    monkeypatch.setattr(diario, "abrir_planilha", lambda: PlanilhaFalsa(aba))
    diario.ler_aba.clear()

    app = abrir("pages/4_Diário_de_Bordo.py")
    sem_erros(app)
    next(s for s in app.sidebar.selectbox if s.label == "Mês").set_value("Dezembro 2026").run()
    next(s for s in app.selectbox if s.label == "Dia").set_value("1/dez.").run()
    next(b for b in app.button if b.label == "Lançar").click().run()

    sem_erros(app)
    assert aba.gravacoes == [{"range": "D3", "values": [["ATIVO"]]}]
    assert indicadores(app)["Sem lançamento"] == "0"
    diario.ler_aba.clear()

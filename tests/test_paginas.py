"""As páginas abertas de verdade: upload, filtros e navegação."""

from __future__ import annotations

from pathlib import Path

import pytest
from planilha_falsa import AbaFalsa, PlanilhaFalsa
from streamlit.testing.v1 import AppTest

from services import diario_bordo as diario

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

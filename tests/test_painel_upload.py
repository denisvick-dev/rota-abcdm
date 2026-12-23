"""Testes do painel: o robô saiu, o upload manual continua funcionando."""

import warnings
from pathlib import Path

import pandas as pd
import pytest

PROJETO = Path(__file__).resolve().parent.parent
AMOSTRA = PROJETO / "data" / "exemplos" / "base_diaria_exemplo.csv"


def ler(nome: str) -> str:
    return (PROJETO / nome).read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def _sem_sincronizacao(monkeypatch):
    """Testes hermeticos: nunca baixar a planilha master (rede/CI)."""
    monkeypatch.setenv("ABCDM_SEM_SINCRONIZACAO", "1")


def test_robo_foi_removido_do_projeto():
    assert not (PROJETO / "robo.py").exists()
    assert not (PROJETO / "tests" / "test_robo.py").exists()
    for script in (
        "atualizar_base.bat",
        "configurar_base_diaria.bat",
        "configurar_windows.ps1",
        "criar_atalho_inicializacao.ps1",
        "instalar_python.bat",
        "instalar_tarefa_windows.ps1",
        "robo_automatico.bat",
    ):
        assert not (PROJETO / script).exists(), script
    assert not (PROJETO / "data" / "base_diaria").exists()


def test_painel_nao_importa_nem_menciona_o_robo():
    fonte = ler("streamlit_app.py")
    assert "import robo" not in fonte
    assert "robo." not in fonte
    assert "robot_" not in fonte
    assert "robo_base_diaria" not in fonte


def test_secrets_nao_tem_secao_do_robo():
    try:
        import tomllib
    except ImportError:  # pragma: no cover - Python < 3.11
        pytest.skip("tomllib indisponível")
    dados = tomllib.loads(ler(".streamlit/secrets.toml"))
    assert "robo" not in dados
    assert "usuarios" in dados


def test_readme_nao_documenta_mais_o_robo():
    texto = ler("README.md")
    assert "Robô" not in texto and "robo.py" not in texto
    assert "carregue" in texto.lower()


def test_sidebar_usa_upload_de_arquivo():
    fonte_pagina = ler("pages/2_Volumetria.py")
    fonte_sidebar = ler("components/sidebar.py")
    fonte_layout = ler("components/layout.py")
    assert "def render_upload_sidebar()" in fonte_sidebar
    # O shell unico (components.layout) liga upload -> contexto nas paginas.
    assert "obter_contexto_base(render_upload_sidebar())" in fonte_layout
    assert "contexto_ou_parar()" in fonte_pagina
    assert 'st.file_uploader(\n            "Arquivo CSV, XLSX ou XLSM"' in fonte_sidebar
    assert "MENSAGEM_SEM_BASE" in fonte_layout


def test_diario_de_bordo_integra_navegacao_principal():
    fonte = ler("pages/4_Diário_de_Bordo.py")
    diario = ler("app_pages/diario_bordo.py")

    assert "Diário de Bordo" in fonte
    assert "app_pages.diario_bordo" in fonte
    assert "render_diario_bordo_page" in fonte
    assert "def carregar_planilha(nome_aba: str)" in diario
    assert "1cczU9zFmfylM7NnG-RR07wJXMIReUdxZU-GXqS4CMw8" in diario


def test_painel_abre_sem_arquivo_e_pede_o_upload():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(PROJETO / "pages" / "2_Volumetria.py"), default_timeout=180)
    at.run()

    assert [e.value for e in at.exception] == []
    assert "Carregue um arquivo CSV, XLSX ou XLSM" in " ".join(i.value for i in at.info)
    assert "Volumetria" in " ".join(m.value for m in at.markdown)
    # O painel parou antes de montar os indicadores.
    assert at.session_state.get("robot_sent_file") is None


def test_volumetria_ordena_datas_iso_e_brasileiras_sem_aviso():
    from app_pages.volumetria import _date_sort_key

    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        iso_date = _date_sort_key("2026-12-09 00:00:00")
        brazilian_date = _date_sort_key("10/12/2026")

    assert iso_date == pd.Timestamp("2026-12-09")
    assert brazilian_date == pd.Timestamp("2026-12-10")
    assert captured == []


def test_quebra_abre_sem_base_diaria():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(PROJETO / "pages" / "3_Quebra.py"), default_timeout=180)
    at.run()

    assert [e.value for e in at.exception] == []
    assert "Quebra Geral" in " ".join(m.value for m in at.markdown)
    assert any("Carregue" in info.value for info in at.info)


def test_contagem_global_de_tarefas_e_os_usa_wo_distinta():

    from services import base_diaria as _base
    from services import volumetria as main

    activities = pd.DataFrame(
        {
            "Recurso": ["Ana", "Ana", "Bia"],
            "Número da WO": ["WO1", "WO1", "WO2"],
            "Total de tarefas": ["3", "3", "2"],
            "Contrato": ["C1", "C1", "C2"],
        }
    )

    counts = main.volume_counts(activities, "Contrato")

    assert _base.count_orders(activities) == 2
    assert _base.count_orders(activities, activities["Recurso"].eq("Ana")) == 1
    assert counts["Técnicos"] == 2
    assert counts["Total de tarefas"] == 2
    assert counts["Projeção total de tarefas"] == 14
    assert counts["Projeção contratos"] == 14


def test_resumo_por_tecnico_deduplica_os_e_prefere_status_concluido():

    from services.atividades import summarize_by

    activities = pd.DataFrame(
        {
            "Recurso": ["Ana", "Bia", "Ana"],
            "Número da WO": ["WO1", "WO1", "WO2"],
            "Grupo de status": ["Pendente", "Concluída", "Pendente"],
            "Duração (min)": [20, 30, 40],
        }
    )

    summary = summarize_by(activities, "Recurso", "Técnico")

    assert summary["Total"].sum() == 2
    assert summary.set_index("Técnico").loc["Bia", "Concluída"] == 1
    assert summary.set_index("Técnico").loc["Ana", "Pendente"] == 1


def test_demanda_conta_uma_os_em_uma_unica_faixa_horaria():

    from services import atividades as _atividades

    activities = pd.DataFrame(
        {
            "Data": ["09/12/26", "09/12/26", "09/12/26"],
            "Início": ["08:30", "13:15", "09:15"],
            "Número da WO": ["WO1", "WO1", "WO2"],
        }
    )

    matrix, _, _ = _atividades.demand_heatmap(activities)

    assert int(matrix.to_numpy().sum()) == 2


def test_amostra_de_csv_continua_valida_para_upload():

    tabela = pd.read_csv(AMOSTRA, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    exigidas = [
        "Recurso",
        "Data",
        "Status da Atividade",
        "Endereço",
        "Cidade",
        "Início",
        "Fim",
        "Tipo de Atividade.1",
        "Número da WO",
    ]
    assert [coluna for coluna in exigidas if coluna not in tabela] == []


def test_upload_do_csv_alimenta_o_painel(tmp_path):
    """Fluxo completo: abrir sem arquivo, enviar o CSV e ver os painéis montados."""
    import shutil

    from streamlit.testing.v1 import AppTest

    projeto = tmp_path / "projeto"
    projeto.mkdir()
    shutil.copy(PROJETO / "streamlit_app.py", projeto / "streamlit_app.py")
    shutil.copy(PROJETO / "style.css", projeto / "style.css")
    for pacote in ("components", "app_pages", "pages", "services"):
        shutil.copytree(
            PROJETO / pacote,
            projeto / pacote,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
    (projeto / "data" / "base").mkdir(parents=True)
    for nome in ("baixas.tsv", "ativos.csv"):
        shutil.copy(PROJETO / "data" / "base" / nome, projeto / "data" / "base" / nome)
    (projeto / ".streamlit").mkdir()

    at = AppTest.from_file(str(projeto / "pages" / "3_Quebra.py"), default_timeout=180)
    at.run()
    assert "Carregue um arquivo CSV, XLSX ou XLSM" in " ".join(i.value for i in at.info)

    conteudo = AMOSTRA.read_bytes()
    at.sidebar.file_uploader[0].set_value(
        [("Base Diária 09-12-2026.csv", conteudo, "text/csv")]
    )
    at.run()

    assert [e.value for e in at.exception] == []
    assert [e.value for e in at.error] == []
    captions = [c.value for c in at.caption if c.value.startswith("Arquivo:")]
    assert captions and "Base Diária 09-12-2026.csv" in captions[0]
    # Os painéis aparecem depois da leitura da base (abas Resumo + Detalhe).
    assert any("Resumo" in str(item) for item in at.tabs)


# ---------------------------------------------------------------------------
# Volumetria: classificação, métricas e tabelas do painel renovado
# ---------------------------------------------------------------------------


def _base_volumetria() -> "pd.DataFrame":

    return pd.DataFrame(
        {
            "Número da WO": ["WO1", "WO2", "WO3", "WO4"],
            "Recurso": ["T1", "T1", "T2", "T2"],
            "Status da Atividade": ["concluído", "pendente", "pendente", "pendente"],
            "_StatusBaixa": ["", "Não Executada", "", ""],
            "_EquipeMonitor": ["M1", "M1", "M2", "M2"],
            "_EquipeBase": ["NET-ABCDM"] * 4,
            "_EquipeTecnico": ["T1", "T1", "T2", "T2"],
        }
    )


def test_vol_base_label_encurta_a_regiao():
    from services import volumetria as main

    assert main._vol_base_label("NET-ABCDM") == "ABCDM"
    assert main._vol_base_label("NET-LESTE VT") == "LESTE VT"
    assert main._vol_base_label("") == "ABCDM"
    assert main._vol_base_label("ABCDM") == "ABCDM"


def test_volume_status_frame_classifica_os_tres_resultados():
    from services import volumetria as main

    classified = main.volume_status_frame(_base_volumetria())
    assert classified["_ResultadoVol"].tolist() == [
        "Executada",
        "Não executada",
        "Pendente",
        "Pendente",
    ]


def test_volume_metrics_for_projeta_pela_taxa_atual():
    from services import volumetria as main

    classified = main.volume_status_frame(_base_volumetria())
    orders = main.volume_day_orders(classified)
    metrics = main.volume_metrics_for(orders, 2)

    assert metrics["total"] == 4
    assert metrics["executed"] == 1
    assert metrics["unproductive"] == 1
    assert metrics["pending"] == 2
    assert metrics["decided"] == 2
    assert metrics["exec_rate"] == pytest.approx(0.5)
    assert metrics["break_rate"] == pytest.approx(0.5)
    # Projeção = total alocado × taxa de execução atual.
    assert metrics["projection"] == 2
    assert metrics["orders_per_tech"] == pytest.approx(2.0)
    assert metrics["exec_per_tech"] == pytest.approx(0.5)


def test_volumetry_equipes_table_tem_total_geral_consistente():
    from services import volumetria as main

    classified = main.volume_status_frame(_base_volumetria())
    orders = main.volume_day_orders(classified)
    table = main.volumetry_equipes_table(classified, orders)

    assert list(table.columns) == main.VOL_TEAM_COLUMNS
    assert table["Monitor"].tolist()[-1] == "TOTAL GERAL"
    assert table["Total Alocado"].iloc[-1] == table["Total Alocado"].iloc[:-1].sum()
    assert table["Executadas"].iloc[-1] == table["Executadas"].iloc[:-1].sum()
    assert table["Técnicos"].iloc[-1] == table["Técnicos"].iloc[:-1].sum()
    # Ordenado pelo volume alocado, sem a linha de total no meio.
    corpo = table.iloc[:-1]
    assert corpo["Total Alocado"].is_monotonic_decreasing
    assert set(corpo["Região"]) == {"ABCDM"}


def test_volumetry_technicians_table_mapeia_monitor_e_meta():
    from services import atividades as _atividades
    from services import volumetria as main

    classified = main.volume_status_frame(_base_volumetria())
    orders = main.volume_day_orders(classified)
    table = main.volumetry_technicians_table(classified, orders)

    assert list(table.columns) == main.VOL_TECHNICIAN_COLUMNS
    assert table["Técnico"].tolist()[-1] == "TOTAL GERAL"
    tec1 = table.set_index("Técnico").loc["T1"]
    assert tec1["Monitor"] == "M1"
    assert tec1["Total Alocado"] == 2
    assert tec1["Exec/Técnico"] == "1,0"
    assert tec1["% da Meta"] == f"{_atividades.format_percent(1 / main.PROJECTED_ORDERS_PER_TECHNICIAN)}"


def test_volumetry_base_table_renomeia_e_mapeia_regiao():
    from services import volumetria as main

    classified = main.volume_status_frame(_base_volumetria())
    table = main.volumetry_base_table(classified, None)

    assert list(table.columns) == [
        "O.S.",
        "Técnico",
        "Monitor",
        "Região",
        "Status",
        "Resultado",
    ]
    assert set(table["Região"]) == {"ABCDM"}
    assert set(table["Resultado"]) == {"Executada", "Não executada", "Pendente"}

    com_contrato = classified.assign(Contrato=["C1", "C1", "C2", "C2"])
    table_com_contrato = main.volumetry_base_table(com_contrato, "Contrato")
    assert "Contrato" in table_com_contrato.columns


def test_sidebar_upload_aceita_arquivo_sem_extensao():
    fonte = ler("components/sidebar.py")
    # Sem type=[...] no file_uploader: o Streamlit rejeitaria arquivo sem
    # extensão antes mesmo do loader detectar o formato pelo conteúdo.
    assert 'type=["csv", "xlsx"]' not in fonte


def test_volumetria_e_quebra_tem_paginas_proprias():
    pagina_volumetria = ler("pages/2_Volumetria.py")
    pagina_quebra = ler("pages/3_Quebra.py")
    home = ler("streamlit_app.py")

    assert "render_volumetria_page(contexto.uploaded_file)" in pagina_volumetria
    assert "render_quebra_geral(" in pagina_quebra
    assert "contexto_ou_parar()" in pagina_volumetria
    assert "contexto_ou_parar()" in pagina_quebra
    assert '"pages/2_Volumetria.py"' in home
    assert '"pages/3_Quebra.py"' in home
    assert '"pages/4_Diário_de_Bordo.py"' in home
    # As paginas antigas de Atividades e Producao do dia foram extintas.
    assert not (PROJETO / "pages" / "1_Atividades.py").exists()
    assert not (PROJETO / "pages" / "2_Produção_do_dia.py").exists()


def test_dashboard_whatsapp_da_main():
    from app_pages.compartilhar import gerar_imagem_dashboard, montar_resumo

    home = ler("streamlit_app.py")
    assert "Gerar dashboard p/ WhatsApp" in home
    assert "dashboard_whatsapp" in home

    filtrada = pd.DataFrame(
        {
            "Número da WO": ["WO1", "WO2", "WO3", "WO4"],
            "Contrato*": ["C1", "C2", "C3", "C4"],
            "Recurso": ["ANA", "BIA", "ANA", "BIA"],
            "Data": ["09/12/2026"] * 4,
            "Status da Atividade": ["concluído", "pendente", "concluído", "pendente"],
            "_StatusBaixa": ["Executada", "Não Executada", "Executada", "Não mapeado"],
            "_Baixa": [
                "409 - CONCLUIDO",
                "106 - CLIENTE AUSENTE",
                "409 - CONCLUIDO",
                "Não informado",
            ],
            "Tipo O.S 1": ["1 - ADESAO"] * 4,
            "Total": [4, 2, 3, 3],
            "Improdutivo": [1, 2, 0, 2],
        }
    )
    resumo = montar_resumo(filtrada, "Base Diária")
    assert resumo["contratos"] == 4
    assert resumo["os_total"] == 12
    # A quebra ignora pendentes no numerador e no denominador: 2 / (12 - 3).
    assert resumo["quebra"] == 2 / 9
    assert "Quebra" in resumo["texto_whatsapp"]
    imagem = gerar_imagem_dashboard(resumo)
    assert imagem[:8] == b"\x89PNG\r\n\x1a\n"

"""Testes do painel: o robô saiu, o upload manual continua funcionando."""

from pathlib import Path

import pytest

PROJETO = Path(__file__).resolve().parent.parent
AMOSTRA = PROJETO / "data" / "base_diaria_exemplo.csv"


def ler(nome: str) -> str:
    return (PROJETO / nome).read_text(encoding="utf-8")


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
    fonte = ler("main.py")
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
    fonte = ler("main.py")
    assert "def render_upload_sidebar()" in fonte
    assert "uploaded_file = render_upload_sidebar()" in fonte
    assert 'st.file_uploader(\n            "Arquivo CSV ou XLSX"' in fonte
    assert 'st.info("Carregue um arquivo CSV ou XLSX pela sidebar para visualizar os dados.")' in fonte


def test_painel_abre_sem_arquivo_e_pede_o_upload():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(PROJETO / "main.py"), default_timeout=180)
    at.run()

    assert [e.value for e in at.exception] == []
    assert "Carregue um arquivo CSV ou XLSX" in " ".join(i.value for i in at.info)
    assert [t.value for t in at.title] == ["Painel de atividades ABCDM"]
    # O painel parou antes de montar os indicadores.
    assert at.session_state.get("robot_sent_file") is None


def test_amostra_de_csv_continua_valida_para_upload():
    import pandas as pd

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
    for nome in ("main.py", "atividades.py"):
        shutil.copy(PROJETO / nome, projeto / nome)
    (projeto / "data").mkdir()
    for nome in ("baixas.tsv", "ativos.csv"):
        shutil.copy(PROJETO / "data" / nome, projeto / "data" / nome)
    (projeto / ".streamlit").mkdir()

    at = AppTest.from_file(str(projeto / "main.py"), default_timeout=180)
    at.run()
    assert "Carregue um arquivo CSV ou XLSX" in " ".join(i.value for i in at.info)

    conteudo = AMOSTRA.read_bytes()
    at.sidebar.file_uploader[0].set_value(
        [("Base Diária 09-12-2026.csv", conteudo, "text/csv")]
    )
    at.run()

    assert [e.value for e in at.exception] == []
    assert [e.value for e in at.error] == []
    captions = [c.value for c in at.caption if c.value.startswith("Arquivo:")]
    assert captions and "Base Diária 09-12-2026.csv" in captions[0]
    # Os painéis aparecem depois da leitura da base (título da visão executiva).
    assert any("Visão executiva" in str(item) for item in at.tabs)

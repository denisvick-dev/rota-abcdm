"""Testes do robô da base diária (robo.py) e do painel quando ele está configurado."""

import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import robo

PANEL_PATH = Path(__file__).resolve().parent.parent / "main.py"


def make_file(folder: Path, name: str, seconds_ago: float, contents: bytes = b"a,b\n1,2\n") -> Path:
    """Cria uma planilha com data de modificação controlada."""
    path = folder / name
    path.write_bytes(contents)
    timestamp = time.time() - seconds_ago
    path.touch()
    import os

    os.utime(path, (timestamp, timestamp))
    return path


def test_escolhe_csv_de_modificacao_mais_recente(tmp_path):
    old = make_file(tmp_path, "base 01-12.csv", 120)
    new = make_file(tmp_path, "base 02-12.xlsx", 10)
    make_file(tmp_path, "notas.txt", 1)
    make_file(tmp_path, "rascunho.tmp", 1)

    latest, others = robo.find_latest(tmp_path)

    assert latest.path == new
    assert [item.path for item in others] == [old]


def test_ignora_arquivos_temporarios_do_excel(tmp_path):
    real = make_file(tmp_path, "base 02-12.xlsx", 60)
    fake = make_file(tmp_path, "~$base 02-12.xlsx", 1)
    assert fake.name.startswith("~$")

    latest, _ = robo.find_latest(tmp_path)

    assert latest.path == real


def test_pasta_vazia_da_erro_explicito(tmp_path):
    with pytest.raises(robo.RobotError, match="Nenhum arquivo"):
        robo.find_latest(tmp_path)


def test_pasta_inexistente_da_erro_explicito(tmp_path):
    with pytest.raises(robo.RobotError, match="não foi encontrada"):
        robo.find_latest(tmp_path / "nao-existe")


def test_copia_a_base_mais_recente_e_grava_manifesto(tmp_path):
    origem = tmp_path / "origem"
    destino = tmp_path / "destino"
    origem.mkdir()
    latest = make_file(origem, "base 02-12.csv", 5)
    make_file(origem, "base 01-12.csv", 500)

    result = robo.run(origem, destination=destino)

    assert result.copied is True
    assert result.destination == destino / "base 02-12.csv"
    assert result.destination.read_bytes() == latest.read_bytes()
    assert result.other_files == 1
    manifest = result.manifest.read_text(encoding="utf-8")
    assert "base 02-12.csv" in manifest
    assert '"copiado": true' in manifest


def test_segunda_execucao_nao_copia_de_novo(tmp_path):
    origem = tmp_path / "origem"
    destino = tmp_path / "destino"
    origem.mkdir()
    make_file(origem, "base 02-12.csv", 5)

    first = robo.run(origem, destination=destino)
    second = robo.run(origem, destination=destino)

    assert first.copied is True
    assert second.copied is False
    assert second.destination == first.destination


def test_base_nova_no_destino_substitui_quando_a_origem_muda(tmp_path):
    origem = tmp_path / "origem"
    destino = tmp_path / "destino"
    origem.mkdir()

    make_file(origem, "base 02-12.csv", 60)
    first = robo.run(origem, destination=destino)

    make_file(origem, "base 03-12.csv", 0)
    second = robo.run(origem, destination=destino)

    assert second.copied is True
    assert second.destination.name == "base 03-12.csv"
    assert second.destination.read_bytes() == b"a,b\n1,2\n"
    assert first.destination.exists()  # A base anterior continua disponível.


def test_sem_copiar_nao_cria_pasta_de_destino(tmp_path):
    origem = tmp_path / "origem"
    destino = tmp_path / "destino"
    origem.mkdir()
    make_file(origem, "base 02-12.csv", 5)

    result = robo.run(origem, destination=destino, copy=False)

    assert result.copied is False
    assert not destino.exists()


def test_pasta_extra_mais_nova_vence(tmp_path):
    origem = tmp_path / "area_de_trabalho"
    extra = tmp_path / "desktop"
    destino = tmp_path / "destino"
    origem.mkdir()
    extra.mkdir()
    make_file(origem, "base 02-12.csv", 120)
    extra_new = make_file(extra, "base 03-12.xlsx", 5)

    result = robo.run(origem, destination=destino, extra_folders=[extra])

    assert result.source.path == extra_new
    assert result.destination.name == "base 03-12.xlsx"


def test_pasta_extra_inexistente_nao_derruba(tmp_path):
    origem = tmp_path / "origem"
    origem.mkdir()
    make_file(origem, "base 02-12.csv", 5)

    result = robo.run(
        origem,
        destination=tmp_path / "destino",
        extra_folders=[tmp_path / "nao-existe"],
    )

    assert result.source.path.name == "base 02-12.csv"


def test_caminho_com_variavel_do_windows(monkeypatch):
    monkeypatch.setenv("USERPROFILE", r"C:\Users\denis.vick")
    resolved = robo.base_folder_from()
    assert str(resolved) == (
        "C:\\Users\\denis.vick\\OneDrive - TOTALE TECNOLOGIA"
        "\\Área de Trabalho\\Base Diária"
    )


def test_variavel_inexistente_no_caminho_da_erro_explicito(monkeypatch):
    monkeypatch.delenv("ROTA_VAR_INEXISTENTE", raising=False)
    with pytest.raises(robo.RobotError, match="ROTA_VAR_INEXISTENTE"):
        robo.base_folder_from(r"%ROTA_VAR_INEXISTENTE%\Base Diária")


def test_empate_de_modificacao_usa_nome_do_arquivo(tmp_path):
    moment = datetime.now(timezone.utc) - timedelta(minutes=5)
    first = robo.BaseFile(tmp_path / "a.csv", moment, None, 1)
    second = robo.BaseFile(tmp_path / "b.csv", moment, None, 1)
    assert robo.newest_base([first, second]).path.name == "b.csv"


def test_cli_json_sem_copiar(tmp_path, capsys):
    origem = tmp_path / "origem"
    origem.mkdir()
    make_file(origem, "base 02-12.csv", 5)

    exit_code = robo.main(
        ["--pasta", str(origem), "--destino", str(tmp_path / "destino"), "--sem-copiar", "--json"]
    )

    output = capsys.readouterr().out
    assert exit_code == 0
    assert '"arquivo": "base 02-12.csv"' in output


def test_cli_informa_erro_sem_traceback(tmp_path, capsys):
    exit_code = robo.main(["--pasta", str(tmp_path / "nao-existe")])
    assert exit_code == 1
    assert "ERRO:" in capsys.readouterr().err


def test_painel_importa_o_robo():
    source = PANEL_PATH.read_text(encoding="utf-8")
    assert "import robo" in source
    assert "Buscar base mais recente" in source


def test_pastas_extras_via_ambiente(monkeypatch, tmp_path):
    extra = tmp_path / "desktop"
    extra.mkdir()
    monkeypatch.setenv("ROTA_BASE_DIARIA_EXTRAS", f"{extra};{tmp_path / 'outra'}")
    assert robo.extra_folders_from() == [str(extra), str(tmp_path / "outra")]


@pytest.mark.parametrize("intervalo", ["10", 0, "abc", None])
def test_intervalo_invalido_da_erro(intervalo, monkeypatch):
    monkeypatch.delenv("ROTA_BASE_DIARIA_INTERVALO", raising=False)
    if intervalo == "abc":
        with pytest.raises(robo.RobotError, match="Intervalo inválido"):
            robo.interval_from(intervalo)
    elif intervalo is not None:
        with pytest.raises(robo.RobotError, match="muito curto"):
            robo.interval_from(intervalo)
    else:
        assert robo.interval_from() == robo.DEFAULT_INTERVAL_SECONDS


def test_sync_once_nao_derruba_quando_a_pasta_some(tmp_path, caplog):
    logger = robo.setup_logging(tmp_path / "logs")
    assert robo.sync_once(tmp_path / "nao-existe", tmp_path / "destino", logger=logger) is None


def test_watch_copia_e_registra_log(tmp_path, monkeypatch):
    origem = tmp_path / "origem"
    destino = tmp_path / "destino"
    origem.mkdir()
    make_file(origem, "base 02-12.csv", 5)
    # Logger próprio do teste: o logger global é criado uma única vez por processo.
    logger = logging.getLogger("robo_base_diaria_teste_watch")
    logger.setLevel(logging.INFO)
    destino.mkdir()
    handler = logging.FileHandler(destino / robo.LOG_FILE_NAME, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.handlers = [handler]

    def stop_after_first_sleep(_seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr(robo.time, "sleep", stop_after_first_sleep)
    with pytest.raises(KeyboardInterrupt):
        robo.watch(origem, destination=destino, interval=30, logger=logger)

    assert (destino / "base 02-12.csv").exists()
    log = (destino / robo.LOG_FILE_NAME).read_text(encoding="utf-8")
    assert "Base atualizada: base 02-12.csv" in log


def test_painel_carrega_a_base_do_robo_automaticamente(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    destino = PANEL_PATH.parent / "data" / "base_diaria"
    amostra = PANEL_PATH.parent / "data" / "base_diaria" / "base_diaria_exemplo.csv"
    nome = "teste_auto_robo.csv"
    alvo = destino / nome
    alvo.write_bytes(amostra.read_bytes())
    try:
        at = AppTest.from_file(str(PANEL_PATH), default_timeout=180)
        at.run()
        assert [e.value for e in at.exception] == []
        captions = [c.value for c in at.caption if c.value.startswith("Arquivo:")]
        assert any(nome in value for value in captions), captions
        assert at.session_state["robot_sent_source"] == "robo"
    finally:
        alvo.unlink(missing_ok=True)


# ---- configuração da máquina (calibração + secrets.toml) ----

def test_calibrate_ignora_caminho_padrao_e_acha_area_de_trabalho(tmp_path, monkeypatch):
    perfil = tmp_path / "perfil"
    pasta = perfil / "OneDrive - TOTALE TECNOLOGIA" / "Área de Trabalho" / "Base Diária"
    pasta.mkdir(parents=True)
    make_file(pasta, "base 02-12.csv", 5)
    monkeypatch.setenv("HOME", str(perfil))
    monkeypatch.delenv("USERPROFILE", raising=False)
    monkeypatch.delenv("PUBLIC", raising=False)

    assert robo.calibrate() == pasta


def test_calibrate_aceita_desktop_sem_acento(tmp_path, monkeypatch):
    perfil = tmp_path / "perfil"
    pasta = perfil / "OneDrive - Contoso" / "Desktop" / "Base Diária"
    pasta.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(perfil))
    monkeypatch.delenv("USERPROFILE", raising=False)
    monkeypatch.delenv("PUBLIC", raising=False)

    assert robo.calibrate() == pasta


def test_calibrate_prefere_pasta_com_planilhas(tmp_path, monkeypatch):
    perfil = tmp_path / "perfil"
    vazia = perfil / "OneDrive - A" / "Área de Trabalho" / "Base Diária"
    com_arquivos = perfil / "OneDrive - B" / "Área de Trabalho" / "Base Diária"
    vazia.mkdir(parents=True)
    com_arquivos.mkdir(parents=True)
    make_file(com_arquivos, "base 02-12.csv", 5)
    monkeypatch.setenv("HOME", str(perfil))
    monkeypatch.delenv("USERPROFILE", raising=False)
    monkeypatch.delenv("PUBLIC", raising=False)

    assert robo.calibrate() == com_arquivos


def test_calibrate_sem_candidatas_devolve_none(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("USERPROFILE", raising=False)
    monkeypatch.delenv("PUBLIC", raising=False)
    assert robo.calibrate() is None


def test_run_calibra_pasta_configurada_que_nao_existe(tmp_path, monkeypatch):
    perfil = tmp_path / "perfil"
    pasta = perfil / "OneDrive - TOTALE TECNOLOGIA" / "Área de Trabalho" / "Base Diária"
    pasta.mkdir(parents=True)
    make_file(pasta, "base 09-12.csv", 5)
    monkeypatch.setenv("HOME", str(perfil))
    monkeypatch.delenv("USERPROFILE", raising=False)
    monkeypatch.delenv("PUBLIC", raising=False)

    result = robo.run(
        tmp_path / "pasta-antiga",
        destination=tmp_path / "destino",
    )

    assert result.source.path.name == "base 09-12.csv"
    assert (tmp_path / "destino" / "base 09-12.csv").exists()


def test_calibrate_respeita_pasta_informada(tmp_path):
    pasta = tmp_path / "Base Diária"
    pasta.mkdir()
    assert robo.calibrate(str(pasta)) == pasta


def test_pasta_padrao_usa_home_quando_userprofile_falta(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("USERPROFILE", raising=False)
    resolved = robo.base_folder_from()
    assert str(resolved).startswith(str(tmp_path))


def test_write_panel_settings_preserva_outras_secoes(tmp_path):
    import tomllib

    secrets = tmp_path / "secrets.toml"
    original = '[gcp_service_account]\ntype = "service_account"\n\n[usuarios.denis]\nsenha = "x"\n'
    secrets.write_text(original, encoding="utf-8")

    robo.write_panel_settings(
        r"C:\Users\denis.vick\OneDrive - TOTALE TECNOLOGIA\Área de Trabalho\Base Diária",
        secrets_path=secrets,
        interval=90,
    )
    data = tomllib.loads(secrets.read_text(encoding="utf-8"))

    assert data["usuarios"]["denis"]["senha"] == "x"
    assert data["gcp_service_account"]["type"] == "service_account"
    assert data["robo"]["intervalo_painel"] == 90
    assert data["robo"]["pasta_base_diaria"].endswith(r"Base Diária")


def test_write_panel_settings_nao_duplica_secao_robo(tmp_path):
    import tomllib

    secrets = tmp_path / "secrets.toml"
    secrets.write_text("[robo]\npasta_base_diaria = \"antiga\"\n", encoding="utf-8")

    robo.write_panel_settings(r"C:\Nova\Base Diária", secrets_path=secrets, interval=30)

    text = secrets.read_text(encoding="utf-8")
    assert text.count("[robo]") == 1
    data = tomllib.loads(text)
    assert data["robo"]["pasta_base_diaria"].endswith(r"Base Diária")
    assert data["robo"]["intervalo_painel"] == 30


def test_configure_copia_e_grava_configuracao(tmp_path, monkeypatch):
    perfil = tmp_path / "perfil"
    pasta = perfil / "OneDrive - TOTALE TECNOLOGIA" / "Área de Trabalho" / "Base Diária"
    pasta.mkdir(parents=True)
    make_file(pasta, "base 02-12.csv", 5)
    monkeypatch.setenv("HOME", str(perfil))
    monkeypatch.delenv("USERPROFILE", raising=False)
    monkeypatch.delenv("PUBLIC", raising=False)
    secrets = tmp_path / "secrets.toml"
    secrets.write_text("[usuarios.denis]\nsenha = \"x\"\n", encoding="utf-8")

    summary = robo.configure(
        None,
        destination=tmp_path / "destino",
        panel_interval=45,
        secrets_path=secrets,
    )

    assert summary["pasta"] == str(pasta)
    assert summary["arquivo"] == "base 02-12.csv"
    assert (tmp_path / "destino" / "base 02-12.csv").exists()
    assert "intervalo_painel = 45" in secrets.read_text(encoding="utf-8")


def test_configure_sem_pasta_da_erro_com_dica(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("USERPROFILE", raising=False)
    monkeypatch.delenv("PUBLIC", raising=False)

    exit_code = robo.main(["--configurar", "--destino", str(tmp_path / "destino")])

    assert exit_code == 1
    assert "--pasta" in capsys.readouterr().err


def test_cli_configurar_tambem_aceita_sem_copiar(tmp_path, monkeypatch, capsys):
    perfil = tmp_path / "perfil"
    pasta = perfil / "OneDrive - X" / "Área de Trabalho" / "Base Diária"
    pasta.mkdir(parents=True)
    make_file(pasta, "base 02-12.csv", 5)
    monkeypatch.setenv("HOME", str(perfil))
    monkeypatch.delenv("USERPROFILE", raising=False)
    monkeypatch.delenv("PUBLIC", raising=False)
    destino = tmp_path / "destino"

    secrets = tmp_path / "secrets.toml"
    secrets.write_text("[usuarios.denis]\nsenha = \"x\"\n", encoding="utf-8")
    # A CLI grava na secrets.toml real do projeto: isola para não alterar o painel.
    original = robo.write_panel_settings
    def gravar_no_tmp(folder, **kwargs):
        kwargs.pop("secrets_path", None)
        return original(folder, secrets_path=secrets, **kwargs)

    monkeypatch.setattr(robo, "write_panel_settings", gravar_no_tmp)

    exit_code = robo.main(
        ["--configurar", "--sem-copiar", "--destino", str(destino),
         "--pasta", str(pasta), "--intervalo-painel", "15"]
    )

    saida = capsys.readouterr()
    assert exit_code == 0
    assert "Pasta da Base Diária" in saida.out
    assert not (destino / "base 02-12.csv").exists()


def test_painel_sincroniza_da_origem_sem_tarefa_agendada(tmp_path):
    """Com sincronizar_na_origem, o painel copia a base da pasta do OneDrive sozinho.

    Roda em subprocesso: o cache de secrets do Streamlit é global ao processo.
    """
    import shutil
    import subprocess
    import sys

    projeto = tmp_path / "projeto"
    (projeto / ".streamlit").mkdir(parents=True)
    (projeto / "data").mkdir()
    for arquivo in ("main.py", "atividades.py", "robo.py"):
        shutil.copy(PANEL_PATH.parent / arquivo, projeto / arquivo)
    for arquivo in ("baixas.tsv", "ativos.csv"):
        shutil.copy(PANEL_PATH.parent / "data" / arquivo, projeto / "data" / arquivo)
    origem = tmp_path / "origem"
    origem.mkdir()
    amostra = PANEL_PATH.parent / "data" / "base_diaria" / "base_diaria_exemplo.csv"
    (projeto / "data" / "base_diaria").mkdir()
    shutil.copy(amostra, projeto / "data" / "base_diaria" / "antiga.csv")
    (projeto / ".streamlit" / "secrets.toml").write_text(
        "[robo]\n"
        f'pasta_base_diaria = "{origem.as_posix()}"\n'
        'pasta_destino = "data/base_diaria"\n'
        "sincronizar_na_origem = true\n"
        "atualizacao_automatica = true\n"
        "intervalo_painel = 30\n",
        encoding="utf-8",
    )

    verificador = projeto / "verificar.py"
    verificador.write_text(
        "from pathlib import Path\n"
        "import shutil, time\n"
        "from streamlit.testing.v1 import AppTest\n"
        "at = AppTest.from_file(str(Path(__file__).parent / 'main.py'), default_timeout=180)\n"
        "at.run()\n"
        "print('primeira:', at.session_state['robot_sent_name'])\n"
        f"shutil.copy({str(amostra)!r}, {str(origem / 'Base Diária 09-12-2026.csv')!r})\n"
        "at.run()\n"
        "print('segunda:', at.session_state['robot_sent_name'])\n"
        "print('excecoes:', [e.value for e in at.exception])\n",
        encoding="utf-8",
    )
    # O Streamlit procura a .streamlit/secrets.toml no diretório de trabalho.
    resultado = subprocess.run(
        [sys.executable, str(verificador)],
        capture_output=True,
        text=True,
        timeout=300,
        cwd=str(projeto),
    )

    saida = resultado.stdout
    assert resultado.returncode == 0, resultado.stderr
    assert "primeira: antiga.csv" in saida, saida
    assert "segunda: Base Diária 09-12-2026.csv" in saida, saida
    assert "excecoes: []" in saida, saida
    assert (projeto / "data" / "base_diaria" / "Base Diária 09-12-2026.csv").exists()


# ---- scripts do Windows: procura do Python --------------------------------

PROJECT = PANEL_PATH.parent


def ler(nome: str) -> str:
    return (PROJECT / nome).read_text(encoding="utf-8")


def test_bat_procura_python_em_varios_lugares():
    bat = ler("configurar_base_diaria.bat")
    # PATH, launcher py, instalações do usuário, Program Files, Anaconda e venv.
    assert "where python" in bat
    assert "where py" in bat
    assert "%LocalAppData%\\Programs\\Python" in bat
    assert "%ProgramFiles%\\Python" in bat
    assert "anaconda3" in bat
    assert ".venv\\Scripts\\python.exe" in bat
    # Testa o python de verdade (a Microsoft Store cria um "python" falso no PATH).
    assert '-c "import sys"' in bat
    # Aceita o caminho do Python como primeiro argumento.
    assert 'if exist "%~1" set "PY=%~1"' in bat


def test_bat_instala_bibliotecas_e_abre_o_painel_com_o_python_encontrado():
    bat = ler("configurar_base_diaria.bat")
    assert "import streamlit, pandas, pydeck, openpyxl" in bat
    assert '-m pip install -r "%~dp0requirements.txt"' in bat
    assert 'start "" "%PY%" -m streamlit run main.py' in bat
    assert '"%PY%" robo.py --configurar' in bat


def test_bat_de_erro_sugere_winget_e_caminho_manual():
    bat = ler("configurar_base_diaria.bat")
    assert "winget install -e --id Python.Python.3.12" in bat
    assert 'configurar_base_diaria.bat "C:\\caminho\\python.exe"' in bat
    assert "Add python.exe to PATH" in bat


def test_instalador_python_usa_winget_com_fallback_para_o_site():
    script = ler("instalar_python.bat")
    assert "winget install -e --id Python.Python.3.12" in script
    assert "https://www.python.org/downloads/" in script


def test_script_ps1_aceita_python_em_parametro():
    script = ler("instalar_tarefa_windows.ps1")
    assert 'param([string]$Python = "")' in script
    assert 'Join-Path (Split-Path -Parent $Python) "pythonw.exe"' in script


def test_ps1_principal_procura_python_fora_do_path():
    script = ler("configurar_windows.ps1")
    assert "winget install -e --id Python.Python.3.12" in script
    assert "Programs\\Python" in script
    assert "anaconda3" in script


# ---- argparse e textos com "%" (regressão: badly formed help string) ----

def test_parser_formata_ajuda_com_caminho_percentual():
    """O caminho padrão tem %USERPROFILE%: o help precisa escapar o %."""
    parser = robo.build_parser()
    ajuda = parser.format_help()  # no Python 3.14 isso falhava com ValueError

    assert "%USERPROFILE%" in ajuda
    assert "{USERPROFILE}" not in ajuda


def test_parser_aceita_argumentos_com_caminho_percentual():
    args = robo.build_parser().parse_args(
        ["--configurar", "--pasta", r"%USERPROFILE%\Base Diária", "--intervalo-painel", "30"]
    )
    assert args.configure is True
    assert args.folder == r"%USERPROFILE%\Base Diária"
    assert args.panel_interval == 30


def test_parser_com_caminho_padrao_personalizado(monkeypatch):
    monkeypatch.setattr(robo, "DEFAULT_BASE_FOLDER", r"%USERPROFILE%\OneDrive 100%\Base Diária")
    parser = robo.build_parser()
    assert "100%" in parser.format_help()


def test_ajuda_do_robo_escapa_todos_os_porcentos():
    assert robo.help_text("100% de %USERPROFILE%") == "100%% de %%USERPROFILE%%"


def test_main_mostra_ajuda_sem_erro(capsys):
    with pytest.raises(SystemExit) as excinfo:
        robo.main(["--help"])
    assert excinfo.value.code == 0
    assert "--configurar" in capsys.readouterr().out

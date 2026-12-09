"""Testes do robô da base diária (robo.py) e do painel quando ele está configurado."""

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

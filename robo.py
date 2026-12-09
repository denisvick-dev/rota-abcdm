"""Robô que busca a base diária mais recente na pasta de trabalho do Windows.

As planilhas ficam na pasta sincronizada do OneDrive:

    C:\\Users\\<usuario>\\OneDrive - TOTALE TECNOLOGIA\\Área de Trabalho\\Base Diária

O módulo localiza o arquivo mais novo da pasta (CSV ou XLSX, ignorando planilhas
temporárias do Office), copia para uma pasta local e, opcionalmente, mantém
apenas uma cópia do arquivo mais recente para não acumular bases antigas.

A pasta padrão usa ``%USERPROFILE%`` no lugar do nome do usuário, assim o mesmo
código funciona em qualquer máquina sem edição. Também é possível configurar
outra pasta por argumento de linha de comando, variável de ambiente ou pela
``secrets.toml`` do painel (seção ``[robo]``, chave ``pasta_base_diaria``).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import shutil
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Sequence

DEFAULT_BASE_FOLDER = (
    "%USERPROFILE%\\OneDrive - TOTALE TECNOLOGIA\\Área de Trabalho\\Base Diária"
)
DEFAULT_DESTINATION_FOLDER = str(Path(__file__).resolve().parent / "data" / "base_diaria")
BASE_FOLDER_ENV = "ROTA_BASE_DIARIA"
DESTINATION_ENV = "ROTA_BASE_DIARIA_DESTINO"
EXTRA_FOLDERS_ENV = "ROTA_BASE_DIARIA_EXTRAS"
INTERVAL_ENV = "ROTA_BASE_DIARIA_INTERVALO"
DEFAULT_INTERVAL_SECONDS = 300
LOG_FILE_NAME = "robo_base_diaria.log"
SUPPORTED_EXTENSIONS = (".csv", ".xlsx")
# Arquivos que o Excel e o LibreOffice deixam abertos enquanto a planilha é editada.
TEMPORARY_PREFIXES = ("~$",)
TEMPORARY_SUFFIXES = (".tmp", ".crdownload", ".part")
MANIFEST_FILE_NAME = "robo_base_diaria.json"


class RobotError(RuntimeError):
    """Falha esperada do robô (pasta ausente, sem planilhas etc.)."""


@dataclass(frozen=True)
class BaseFile:
    """Planilha encontrada na pasta, com as datas que o sistema de arquivos informa."""

    path: Path
    modified_at: datetime
    created_at: datetime | None
    size: int

    @property
    def modified_label(self) -> str:
        return self.modified_at.strftime("%d/%m/%Y %H:%M")


@dataclass(frozen=True)
class RobotResult:
    """Resultado da busca e da cópia da base mais recente."""

    source: BaseFile
    destination: Path
    manifest: Path
    copied: bool
    other_files: int
    started_at: datetime
    finished_at: datetime

    @property
    def duration_seconds(self) -> float:
        return (self.finished_at - self.started_at).total_seconds()


def expand_path(raw: str) -> Path:
    """Substitui ``%VAR%``, ``$VAR``, ``~`` e aspas do caminho informado."""
    expanded = os.path.expanduser(raw.strip().strip('"'))

    def windows_var(match: re.Match[str]) -> str:
        name = match.group(1)
        value = os.environ.get(name)
        if not value:
            raise RobotError(
                f"A variável de ambiente {name} do caminho da base não está "
                f"definida: {raw}"
            )
        return value

    expanded = re.sub(r"%([^%]+)%", windows_var, expanded)
    return Path(os.path.expandvars(expanded))


def base_folder_from(value: str | None = None) -> Path:
    """Resolve a pasta da base diária, substituindo ``%VAR%`` e ``~``."""
    raw = value or os.environ.get(BASE_FOLDER_ENV) or DEFAULT_BASE_FOLDER
    return expand_path(raw)


def destination_folder_from(value: str | None = None) -> Path:
    """Resolve a pasta onde a cópia local da base é guardada."""
    raw = value or os.environ.get(DESTINATION_ENV) or DEFAULT_DESTINATION_FOLDER
    return expand_path(raw).resolve()


def extra_folders_from(value: str | Sequence[str] | None = None) -> list[str]:
    """Pastas extras (aceita lista ou vários caminhos separados por ``;``)."""
    if value:
        items = [value] if isinstance(value, str) else list(value)
    else:
        items = re.split(r"\s*[;|]\s*", os.environ.get(EXTRA_FOLDERS_ENV, "").strip())
    return [str(item).strip() for item in items if str(item).strip()]


def interval_from(value: str | int | None = None, default: int = DEFAULT_INTERVAL_SECONDS) -> int:
    """Intervalo do modo automático, em segundos (mínimo de 30)."""
    raw = value if value not in (None, "") else os.environ.get(INTERVAL_ENV, default)
    try:
        seconds = int(str(raw).strip())
    except (TypeError, ValueError):
        raise RobotError(f"Intervalo inválido para o modo automático: {raw}") from None
    if seconds < 30:
        raise RobotError(
            f"Intervalo muito curto para o modo automático: {seconds}s (mínimo: 30s)."
        )
    return seconds


def is_temporary(file_name: str) -> bool:
    """Indica se o nome é de um arquivo temporário criado pelo editor de planilhas."""
    lowered = file_name.casefold()
    return lowered.startswith(TEMPORARY_PREFIXES) or lowered.endswith(TEMPORARY_SUFFIXES)


def list_candidates(folder: Path) -> list[BaseFile]:
    """Lista as planilhas CSV/XLSX da pasta, ignorando temporários e ocultos do Office."""
    if not folder.exists():
        raise RobotError(
            f"A pasta da base diária não foi encontrada: {folder}. "
            "Confira se o OneDrive está sincronizado e se o caminho está correto."
        )
    if not folder.is_dir():
        raise RobotError(f"O caminho da base diária não é uma pasta: {folder}")

    try:
        entries = list(folder.iterdir())
    except OSError as error:
        raise RobotError(f"Não foi possível ler a pasta {folder}: {error}") from error

    candidates: list[BaseFile] = []
    for entry in entries:
        if is_temporary(entry.name) or entry.suffix.casefold() not in SUPPORTED_EXTENSIONS:
            continue
        try:
            stat = entry.stat()
        except OSError:
            # Arquivo em sincronização ou bloqueado: segue para o próximo.
            continue
        if not entry.is_file():
            continue
        created_at = (
            datetime.fromtimestamp(stat.st_ctime).astimezone()
            if getattr(stat, "st_ctime", None)
            else None
        )
        candidates.append(
            BaseFile(
                path=entry,
                modified_at=datetime.fromtimestamp(stat.st_mtime).astimezone(),
                created_at=created_at,
                size=stat.st_size,
            )
        )
    return candidates


def newest_base(files: Iterable[BaseFile]) -> BaseFile | None:
    """Escolhe a planilha mais recente; em empate, o nome de arquivo decide."""
    ordered = sorted(
        files,
        key=lambda item: (item.modified_at, item.path.name.casefold()),
    )
    return ordered[-1] if ordered else None


def find_latest(folder: Path) -> tuple[BaseFile, list[BaseFile]]:
    """Devolve a planilha mais recente da pasta e as demais, da mais nova para a mais antiga."""
    candidates = list_candidates(folder)
    latest = newest_base(candidates)
    if latest is None:
        formatted = ", ".join(SUPPORTED_EXTENSIONS)
        raise RobotError(
            f"Nenhum arquivo {formatted} encontrado em {folder}. "
            "Salve a base diária na pasta e rode o robô novamente."
        )
    others = sorted(
        (item for item in candidates if item.path != latest.path),
        key=lambda item: item.modified_at,
        reverse=True,
    )
    return latest, others


def copy_latest(
    source: BaseFile,
    destination: Path,
) -> Path:
    """Copia a planilha escolhida para a pasta local e devolve o caminho final."""
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / source.path.name
    try:
        if target.exists():
            target.unlink()
        shutil.copy2(source.path, target)
    except OSError as error:
        raise RobotError(
            f"Não foi possível copiar {source.path.name} para {destination}: {error}"
        ) from error
    return target


def write_manifest(result: RobotResult) -> None:
    """Grava um JSON com a última base usada, para integrar com outros processos."""
    payload = {
        "arquivo": result.source.path.name,
        "origem": str(result.source.path),
        "copiado_para": str(result.destination),
        "modificado_em": result.source.modified_at.isoformat(),
        "tamanho_bytes": result.source.size,
        "copiado": result.copied,
        "outros_arquivos_na_pasta": result.other_files,
        "executado_em": result.finished_at.isoformat(),
        "duracao_segundos": round(result.duration_seconds, 3),
    }
    (result.manifest.parent).mkdir(parents=True, exist_ok=True)
    try:
        result.manifest.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError as error:
        raise RobotError(
            f"Não foi possível gravar o manifesto {result.manifest}: {error}"
        ) from error


def run(
    folder: Path | str | None = None,
    *,
    destination: Path | str | None = None,
    copy: bool = True,
    extra_folders: Sequence[Path | str] = (),
) -> RobotResult:
    """Busca a base mais recente; com ``copy`` também copia para a pasta local.

    As ``extra_folders`` entram na comparação (o OneDrive às vezes muda a pasta
    entre "Área de Trabalho" e "Desktop"), então vence a planilha mais nova.
    """
    started_at = datetime.now(timezone.utc)
    source_folder = base_folder_from(str(folder) if folder else None)
    destination_folder = destination_folder_from(str(destination) if destination else None)
    extra_folders = extra_folders_from(extra_folders)

    latest, others = find_latest(source_folder)
    for value in extra_folders:
        extra_folder = base_folder_from(str(value))
        if not extra_folder.is_dir():
            # Pasta extra ausente não é erro: o OneDrive pode usar outro nome.
            continue
        try:
            extra_latest, extra_others = find_latest(extra_folder)
        except RobotError:
            continue
        others.extend(extra_others)
        if extra_latest.modified_at > latest.modified_at:
            others.append(latest)
            latest = extra_latest
        else:
            others.append(extra_latest)
    manifest = destination_folder / MANIFEST_FILE_NAME
    if not copy:
        return RobotResult(
            source=latest,
            destination=latest.path,
            manifest=manifest,
            copied=False,
            other_files=len(others),
            started_at=started_at,
            finished_at=datetime.now(timezone.utc),
        )

    copy_destination = destination_folder / latest.path.name
    if copy_destination.is_file():
        # Se nada mudou desde a última execução, evita copiar de novo a mesma base.
        try:
            unchanged = (
                copy_destination.stat().st_size == latest.size
                and abs(copy_destination.stat().st_mtime - latest.modified_at.timestamp()) < 1
            )
        except OSError:
            unchanged = False
        if unchanged:
            result = RobotResult(
                source=latest,
                destination=copy_destination,
                manifest=manifest,
                copied=False,
                other_files=len(others),
                started_at=started_at,
                finished_at=datetime.now(timezone.utc),
            )
            write_manifest(result)
            return result

    copied_path = copy_latest(latest, destination_folder)
    result = RobotResult(
        source=latest,
        destination=copied_path,
        manifest=manifest,
        copied=True,
        other_files=len(others),
        started_at=started_at,
        finished_at=datetime.now(timezone.utc),
    )
    write_manifest(result)
    return result


def describe(result: RobotResult) -> str:
    """Resumo legível para o console e para o painel."""
    action = "copiado para" if result.copied else "já atualizado em"
    lines = [
        f"Base diária mais recente: {result.source.path.name}",
        f"Pasta de origem: {result.source.path.parent}",
        f"Última modificação: {result.source.modified_label}",
        f"Arquivo {action}: {result.destination}",
    ]
    if result.other_files:
        lines.append(f"Outros arquivos encontrados na pasta: {result.other_files}")
    return "\n".join(lines)


def setup_logging(destination: Path | None, verbose: bool = False) -> logging.Logger:
    """Log em arquivo na pasta de destino e, se pedido, também no console."""
    logger = logging.getLogger("robo_base_diaria")
    logger.setLevel(logging.INFO)
    if logger.handlers:
        return logger
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    if destination is not None:
        try:
            destination.mkdir(parents=True, exist_ok=True)
            file_handler = logging.FileHandler(
                destination / LOG_FILE_NAME, encoding="utf-8"
            )
            file_handler.setFormatter(formatter)
            logger.addHandler(file_handler)
        except OSError:
            # Sem permissão de escrita o robô continua funcionando, só sem log.
            pass
    if verbose:
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)
    return logger


def sync_once(
    folder: Path | str | None,
    destination: Path | str | None,
    extra_folders: Sequence[str] = (),
    logger: logging.Logger | None = None,
) -> RobotResult | None:
    """Uma rodada do robô; devolve None e registra o erro quando a pasta falha."""
    try:
        result = run(folder, destination=destination, extra_folders=extra_folders)
    except RobotError as error:
        if logger is not None:
            logger.warning("Falha ao buscar a base: %s", error)
        return None
    if logger is not None:
        if result.copied:
            logger.info("Base atualizada: %s (origem: %s)", result.destination.name, result.source.path)
        else:
            logger.debug("Base sem mudanças: %s", result.destination.name)
    return result


def watch(
    folder: Path | str | None = None,
    *,
    destination: Path | str | None = None,
    extra_folders: Sequence[str] = (),
    interval: int | str | None = None,
    logger: logging.Logger | None = None,
) -> None:
    """Modo automático: confere a pasta periodicamente e copia quando a base muda."""
    seconds = interval_from(interval)
    if logger is not None:
        logger.info("Modo automático ativo: conferindo a cada %s s", seconds)
    while True:
        sync_once(folder, destination, extra_folders, logger)
        time.sleep(seconds)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Busca a base diária mais recente e copia para a pasta local.",
    )
    parser.add_argument(
        "--pasta",
        dest="folder",
        help=f"Pasta da base diária (padrão: {DEFAULT_BASE_FOLDER}).",
    )
    parser.add_argument(
        "--destino",
        dest="destination",
        help=f"Pasta da cópia local (padrão: {DEFAULT_DESTINATION_FOLDER}).",
    )
    parser.add_argument(
        "--sem-copiar",
        dest="copy",
        action="store_false",
        help="Apenas informa o arquivo mais recente, sem copiar.",
    )
    parser.add_argument(
        "--json",
        dest="as_json",
        action="store_true",
        help="Imprime o resultado em JSON.",
    )
    parser.add_argument(
        "--extras",
        dest="extra_folders",
        help="Pastas extras para comparar, separadas por ponto e vírgula.",
    )
    parser.add_argument(
        "--intervalo",
        dest="interval",
        help=f"Segundos entre as verificações do modo automático (padrão: {DEFAULT_INTERVAL_SECONDS}).",
    )
    parser.add_argument(
        "--automatico",
        dest="watch",
        action="store_true",
        help="Roda continuamente, copiando a base sempre que uma mais nova aparecer.",
    )
    parser.add_argument(
        "--log",
        dest="log",
        action="store_true",
        help="Mostra o log no console (o arquivo de log é sempre gravado no destino).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        destination = destination_folder_from(args.destination)
        extra_folders = extra_folders_from(args.extra_folders)
        if args.watch:
            interval_from(args.interval)
    except RobotError as error:
        print(f"ERRO: {error}", file=sys.stderr)
        return 1

    if args.watch:
        logger = setup_logging(destination, verbose=True)
        print(f"Modo automático: verificando {args.folder or 'a pasta padrão'} "
              f"a cada {interval_from(args.interval)} s. Encerre com Ctrl+C.")
        try:
            watch(
                args.folder,
                destination=destination,
                extra_folders=extra_folders,
                interval=args.interval,
                logger=logger,
            )
        except KeyboardInterrupt:
            print("Modo automático encerrado.")
            return 0
        return 0

    if args.log:
        setup_logging(destination, verbose=False)
    try:
        result = run(
            args.folder,
            destination=destination,
            copy=args.copy,
            extra_folders=extra_folders,
        )
    except RobotError as error:
        print(f"ERRO: {error}", file=sys.stderr)
        return 1

    if args.as_json:
        print(
            json.dumps(
                {
                    "arquivo": result.source.path.name,
                    "origem": str(result.source.path),
                    "destino": str(result.destination),
                    "modificado_em": result.source.modified_at.isoformat(),
                    "copiado": result.copied,
                    "outros_arquivos": result.other_files,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(describe(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

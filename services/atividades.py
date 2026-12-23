"""Leitura e formatação de valores da planilha (texto, horário, baixa e cadastro)."""

from __future__ import annotations

import re
import unicodedata
from typing import NamedTuple

import pandas as pd

EMPTY_VALUES = frozenset({"", "nan", "none", "null", "<na>"})
VERDADEIRO_VALORES = frozenset({"sim", "s", "true", "verdadeiro", "1", "yes"})
CONCLUIU_VALORES = VERDADEIRO_VALORES | {"concluida", "concluido", "concluída", "concluído"}

# Colunas da lista de ativos usadas para identificar a equipe.
ASSET_COLUMNS = ("Técnico", "RE", "Login", "Monitor", "Base", "Situação")

# Aceita "HH:MM", "HH:MM:SS" e horários precedidos de data ("05/12/2026 08:30").
_TIME_PATTERN = re.compile(r"^\s*(?:\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}\s+)?(\d{1,2}):(\d{2})")


# ── Texto ──────────────────────────────────────────────────────────────────


def clean_text(series: pd.Series) -> pd.Series:
    """Normaliza valores textuais: string do pandas, sem espaços nas pontas."""
    return series.astype("string").str.strip()


def is_missing(series: pd.Series) -> pd.Series:
    """Verdadeiro para valores vazios ou sentinelas (nan/none/null/<na>)."""
    cleaned = clean_text(series)
    return cleaned.isna() | cleaned.str.casefold().isin(EMPTY_VALUES)


def is_present(series: pd.Series) -> pd.Series:
    """Verdadeiro quando há conteúdo útil (não vazio e não sentinela)."""
    return ~is_missing(series)


def entity_set(frame: pd.DataFrame, column: str) -> set[str]:
    """Valores distintos preenchidos de uma coluna (sem sentinelas vazias)."""
    values = clean_text(frame[column])
    return set(values[is_present(values)].tolist())


def normalize_header(value: object) -> str:
    """Minúsculas sem acento, para comparar cabeçalhos e status."""
    normalized = unicodedata.normalize("NFKD", str(value or "").strip().casefold())
    return "".join(char for char in normalized if not unicodedata.combining(char))


def normalize_person(value: object) -> str:
    """Reduz nome, login ou RE a uma chave sem acento, caixa ou pontuação."""
    ascii_value = unicodedata.normalize("NFKD", str(value).strip())
    ascii_value = ascii_value.encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Z0-9]+", " ", ascii_value.upper()).strip()


def find_column(columns: list[str], keyword: str) -> str | None:
    """Primeira coluna cujo nome contém ``keyword`` (ignora acento e caixa)."""
    target = normalize_header(keyword)
    return next((column for column in columns if target in normalize_header(column)), None)


def marcacao_verdadeira(values: pd.Series) -> pd.Series:
    """True para marcações afirmativas (Sim/Verdadeiro/True/1)."""
    return clean_text(values).str.casefold().isin(VERDADEIRO_VALORES)


def concluiu_atividade(values: pd.Series) -> pd.Series:
    """Marcações explícitas de conclusão na coluna ``Concluiu Atividade``."""
    return clean_text(values).str.casefold().isin(CONCLUIU_VALORES)


# ── Números e horários ─────────────────────────────────────────────────────


def format_integer(value: float) -> str:
    """Formata um número inteiro no padrão brasileiro (1.234)."""
    return f"{int(value):,}".replace(",", ".")


def format_decimal(value: float, decimals: int = 1) -> str:
    """Formata um número decimal no padrão brasileiro (1.234,5)."""
    if pd.isna(value):
        return "—"
    return f"{value:,.{decimals}f}".translate(str.maketrans(",.", ".,"))


def format_percent(value: float) -> str:
    """Formata uma proporção como porcentagem (85,7%); sem base vira travessão."""
    return "—" if pd.isna(value) else f"{format_decimal(value * 100)}%"


def normalize_time(values: pd.Series) -> pd.Series:
    """Horário no formato hh:mm; o que não puder ser lido fica como veio."""
    parts = clean_text(values).str.extract(_TIME_PATTERN)
    hours = pd.to_numeric(parts[0], errors="coerce")
    minutes = pd.to_numeric(parts[1], errors="coerce")
    valid = hours.between(0, 23) & minutes.between(0, 59)
    formatted = parts[0].str.zfill(2) + ":" + parts[1]
    return formatted.where(valid, values)


# ── Código de baixa ────────────────────────────────────────────────────────


def _codigo_baixa(value: str) -> str:
    match = re.search(r"\b(\d{3})\b", value)
    return match.group(1) if match else ""


def baixa_label(value: str, mapping: dict[str, tuple[str, str]]) -> str:
    """Código com descrição (``106 - Cliente Ausente``) ou o texto original."""
    value = str(value).strip()
    if value.casefold() in EMPTY_VALUES:
        return "Não informado"
    codigo = _codigo_baixa(value)
    return f"{codigo} - {mapping[codigo][0]}" if codigo in mapping else value


def baixa_status(value: str, mapping: dict[str, tuple[str, str]]) -> str:
    """Executada / Não Executada / Pendente conforme ``baixas.tsv``.

    Aceita também o status literal, como a aba Base traz quando não há código.
    """
    value = str(value).strip()
    if value.casefold() in EMPTY_VALUES:
        return "Não mapeado"
    chave = _codigo_baixa(value) or normalize_header(value)
    if chave in mapping:
        return mapping[chave][1]
    literais = {"executada": "Executada", "nao executada": "Não Executada"}
    return literais.get(chave, "Não mapeado")


# ── Cadastro de técnicos ───────────────────────────────────────────────────


class AssetIndex(NamedTuple):
    """Cadastros da lista de ativos indexados por nome, login e RE."""

    by_name: dict[str, dict[str, str]]
    by_login: dict[str, dict[str, str]]
    by_re: dict[str, dict[str, str]]

    def lookup(self, value: str) -> dict[str, str] | None:
        """Cadastro que corresponde ao nome, login ou RE informado."""
        key = normalize_person(value)
        if not key:
            return None
        return next((index[key] for index in self if key in index), None)


def build_asset_index(assets: pd.DataFrame) -> AssetIndex:
    """Indexa a lista de ativos; em nomes repetidos, o cadastro ativo prevalece."""
    records = assets.reindex(columns=list(ASSET_COLUMNS), fill_value="").apply(clean_text)
    inativo = records["Situação"].map(normalize_person).ne("ATIVO").astype(int)
    records = records.iloc[inativo.argsort(kind="stable")]

    def index_by(column: str) -> dict[str, dict[str, str]]:
        index: dict[str, dict[str, str]] = {}
        for key, record in zip(records[column].map(normalize_person), records.to_dict("records")):
            if key:
                index.setdefault(key, record)
        return index

    return AssetIndex(index_by("Técnico"), index_by("Login"), index_by("RE"))

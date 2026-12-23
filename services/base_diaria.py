"""Leitura da base diária (CSV/XLSX/XLSM) e preparo para os painéis."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from datetime import datetime
from io import BytesIO, StringIO
from pathlib import Path
from typing import NamedTuple

import pandas as pd

from services.atividades import (
    ASSET_COLUMNS,
    EMPTY_VALUES,
    baixa_label,
    baixa_status,
    build_asset_index,
    clean_text,
    find_column,
    is_present,
    normalize_header,
)
from services.horario import hoje
from services.ordens import coluna_de_contrato

REQUIRED_COLUMNS = [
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

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "base"
BAIXAS_FILE = DATA_DIR / "baixas.tsv"
ASSETS_FILE = DATA_DIR / "ativos.csv"

DATA_ISO = r"^(\d{4})-(\d{2})-(\d{2})(?:[ T].*)?$"
DELIMITADORES = (";", ",", "\t", "|")

# Primeiros cinco dígitos do CEP em cada cidade atendida.
FAIXAS_DE_CEP = (
    (9000, 9299, "Santo André"),
    (9300, 9399, "Mauá"),
    (9400, 9449, "Ribeirão Pires"),
    (9450, 9499, "Rio Grande da Serra"),
    (9500, 9599, "São Caetano do Sul"),
    (9600, 9899, "São Bernardo do Campo"),
    (9900, 9999, "Diadema"),
)


@dataclass(frozen=True)
class BaseDiaria:
    """Base carregada, filtrada e classificada, igual para todas as páginas."""

    fonte: str
    versao: int | None  # da planilha sincronizada; None no arquivo enviado
    atualizada_em: datetime | None  # de quando são os números
    datas: list[str]
    ordens: pd.DataFrame
    linhas: int
    contratos_vazios: int
    fora_da_rota: int


# ── Leitura do arquivo ─────────────────────────────────────────────────────


def _decodificar(contents: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16", "cp1252", "latin1"):
        try:
            return contents.decode(encoding)
        except UnicodeError:
            continue
    return ""


def _parece_csv(contents: bytes) -> bool:
    """True se o conteúdo parece texto delimitado (arquivo sem extensão)."""
    utf16 = contents[:2] in (b"\xff\xfe", b"\xfe\xff")
    if not contents or (b"\x00" in contents[:4096] and not utf16):
        return False
    try:
        texto = contents.decode("utf-16" if utf16 else "utf-8-sig")
    except UnicodeError:
        return False
    return any(separador in texto[:8192] for separador in DELIMITADORES)


def _ler_csv(contents: bytes) -> pd.DataFrame:
    """Lê o CSV com o separador que produz mais colunas.

    Aspas malformadas derrubam o separador certo; nesse caso, tenta de novo
    tratando as aspas como texto comum.
    """
    texto = _decodificar(contents)
    if not texto.strip():
        raise pd.errors.EmptyDataError("O arquivo CSV está vazio.")
    separadores = list(DELIMITADORES)
    try:
        detectado = csv.Sniffer().sniff(texto[:8192], delimiters=";,|\t").delimiter
        separadores.sort(key=lambda separador: separador != detectado)
    except csv.Error:
        pass

    melhor: pd.DataFrame | None = None
    erro: Exception | None = None
    for aspas in (csv.QUOTE_MINIMAL, csv.QUOTE_NONE):
        for separador in separadores:
            try:
                tabela = pd.read_csv(
                    StringIO(texto),
                    dtype=str,
                    keep_default_na=False,
                    sep=separador,
                    engine="python",
                    quoting=aspas,
                )
            except Exception as falha:  # o pandas usa várias classes de erro
                erro = falha
                continue
            if melhor is None or len(tabela.columns) > len(melhor.columns):
                melhor = tabela
        if melhor is not None and (len(melhor.columns) > 1 or erro is None):
            break
    if melhor is None:
        raise pd.errors.ParserError(f"Não foi possível identificar o separador CSV ({erro}).")
    return melhor


def _ler_tabela(contents: bytes, file_name: str, sheet_name: str | None) -> pd.DataFrame:
    """O conteúdo decide o formato: ``PK`` é XLSX/XLSM; texto delimitado é CSV."""
    extensao = Path(file_name).suffix.casefold()
    if contents[:2] == b"PK" or extensao in {".xlsx", ".xlsm"}:
        return pd.read_excel(
            BytesIO(contents),
            sheet_name=sheet_name or 0,
            dtype=str,
            keep_default_na=False,
            engine="openpyxl",
        )
    if extensao == ".csv" or _parece_csv(contents):
        return _ler_csv(contents)
    raise ValueError(
        f"Formato de arquivo não suportado: {extensao or 'sem extensão'}. Use CSV, XLSX ou XLSM."
    )


# ── Padronização das colunas ───────────────────────────────────────────────


def _cidade_por_cep(cep: object) -> str:
    """Cidade do Grande ABC pela faixa do CEP; recupera o zero à esquerda."""
    digitos = re.sub(r"\D", "", re.sub(r"\.0$", "", str(cep).strip()))
    if len(digitos) < 4:
        return ""
    prefixo = int(digitos.zfill(8 if len(digitos) > 5 else 5)[:5])
    return next((cidade for de, ate, cidade in FAIXAS_DE_CEP if de <= prefixo <= ate), "")


def _inicio_por_periodo(periodo: object) -> str:
    """Horário inicial de referência pela janela do dia."""
    valor = str(periodo).casefold()
    if "manh" in valor:
        return "08:00"
    if "tarde ii" in valor or "tarde 2" in valor:
        return "17:00"
    return "13:00" if "tarde" in valor else ""


def _padronizar_colunas(data: pd.DataFrame) -> pd.DataFrame:
    """Leva os nomes da aba Base (Rota ABCDM) aos nomes usados no painel.

    Só preenche o que falta. A exceção é ``Tipo Atividade`` (Novos Domicílios,
    Mudança de Pacote...), que sempre prevalece: a aba Base também traz as
    colunas do TOA ``Tipo de Atividade`` ("Normal") e ``Tipo de Atividade_2``.
    """
    data.columns = [str(column).strip() for column in data.columns]

    def presente(*nomes: str) -> str | None:
        return next((nome for nome in nomes if nome in data.columns), None)

    renomear: dict[str, str] = {}
    if presente("Tipo Atividade"):
        data["Tipo de Atividade.1"] = data["Tipo Atividade"]
    elif not presente("Tipo de Atividade.1") and presente("Tipo de Atividade"):
        renomear["Tipo de Atividade"] = "Tipo de Atividade.1"
    if not presente("Status da Atividade"):
        # A aba Base tem duas colunas de status: a da baixa e a da atividade.
        if secundario := presente("Status.2", "Status.1"):
            renomear[secundario] = "Status da Atividade"
            if presente("Status"):
                renomear["Status"] = "Status da Baixa"
        elif presente("Status"):
            renomear["Status"] = "Status da Atividade"
    if not presente("Endereço") and presente("Endereço Completo"):
        renomear["Endereço Completo"] = "Endereço"
    data = data.rename(columns=renomear)

    if not presente("Número da WO") and (origem := coluna_de_contrato(data)) in data.columns:
        data["Número da WO"] = data[origem]
    if presente("Período"):
        if not presente("Data"):
            # Arquivo operacional do dia: sem data na planilha, vale hoje.
            data["Data"] = hoje().strftime("%d/%m/%Y")
        if not presente("Início"):
            data["Início"] = data["Período"].map(_inicio_por_periodo)
    if not presente("Fim") and presente("Fim Janela"):
        data["Fim"] = data["Fim Janela"]
    if not presente("Cidade") and (origem := presente("CEP", "CEP/Código Postal")):
        data["Cidade"] = data[origem].map(_cidade_por_cep)
    return data


def load_activities(contents: bytes, file_name: str, sheet_name: str | None = None) -> pd.DataFrame:
    """Lê a base diária e devolve as colunas com os nomes do painel."""
    return _padronizar_colunas(_ler_tabela(contents, file_name, sheet_name))


# ── Referências ────────────────────────────────────────────────────────────


def load_baixas() -> dict[str, tuple[str, str]]:
    """Código (ou texto) da baixa → descrição e status."""
    reference = pd.read_csv(BAIXAS_FILE, sep="\t", dtype=str, keep_default_na=False)
    mapping: dict[str, tuple[str, str]] = {}
    for value, status in zip(reference["Cód.Baixa"].str.strip(), reference["Status"].str.strip()):
        codigo, separador, descricao = (parte.strip() for parte in value.partition("-"))
        if separador and codigo.isdigit():
            # Em códigos repetidos vale a primeira descrição.
            mapping.setdefault(codigo, (descricao, status))
        else:
            mapping.setdefault(normalize_header(value), (value, status))
    return mapping


def load_asset_snapshot() -> pd.DataFrame | None:
    """Lista de ativos incluída no painel, ou None quando não pode ser usada."""
    try:
        assets = pd.read_csv(ASSETS_FILE, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    except (OSError, UnicodeDecodeError, pd.errors.ParserError, pd.errors.EmptyDataError):
        return None
    assets.columns = [str(column).strip() for column in assets.columns]
    return assets if set(ASSET_COLUMNS).issubset(assets.columns) else None


# ── Preparo ────────────────────────────────────────────────────────────────


class PreparedActivities(NamedTuple):
    """Base limpa e quantas linhas saíram por não terem contrato."""

    data: pd.DataFrame
    contract_column: str
    removed_empty_contracts: int


def _coluna_de_baixa(columns: list[str]) -> str | None:
    """``Cód.Baixa`` tem prioridade; depois ``Cód de Baixa 1`` e semelhantes."""
    return (
        find_column(columns, "cod.baixa")
        or ("Cód de Baixa 1" if "Cód de Baixa 1" in columns else None)
        or find_column(columns, "cod de baixa")
        or find_column(columns, "baixa")
    )


def prepare_activities(activities: pd.DataFrame) -> PreparedActivities:
    """Completa as colunas, descarta contratos vazios e traduz as baixas."""
    cleaned = activities.copy()
    for column in REQUIRED_COLUMNS:
        cleaned[column] = clean_text(cleaned[column]) if column in cleaned.columns else ""
    # Célula de data do Excel chega como "2026-12-23 00:00:00".
    cleaned["Data"] = cleaned["Data"].str.replace(DATA_ISO, r"\3/\2/\1", regex=True)

    contract_column = coluna_de_contrato(cleaned)
    has_contract = is_present(cleaned[contract_column])
    cleaned = cleaned.loc[has_contract].copy()

    baixa_column = _coluna_de_baixa(list(cleaned.columns))
    if baixa_column:
        baixas = load_baixas()
        codigos = clean_text(cleaned[baixa_column]).fillna("")
        cleaned["_Baixa"] = [baixa_label(codigo, baixas) for codigo in codigos]
        cleaned["_StatusBaixa"] = [baixa_status(codigo, baixas) for codigo in codigos]
    return PreparedActivities(cleaned, contract_column, int((~has_contract).sum()))


def filter_activities(activities: pd.DataFrame, selections: dict[str, list[str]]) -> pd.DataFrame:
    """Aplica as seleções da barra lateral (coluna → valores aceitos)."""
    filtered = activities
    for column, values in selections.items():
        if values and column in filtered.columns:
            filtered = filtered[filtered[column].isin(values)]
    return filtered


def add_team_metadata(activities: pd.DataFrame, assets: pd.DataFrame | None) -> pd.DataFrame:
    """Vincula cada linha ao cadastro do técnico (por login e, sem ele, por nome).

    O monitor escrito na própria planilha prevalece sobre o do cadastro.
    """
    data = activities.copy()

    def valores(coluna: str | None) -> list[str]:
        if coluna is None or coluna not in data.columns:
            return [""] * len(data)
        texto = clean_text(data[coluna]).fillna("")
        return ["" if valor.casefold() in EMPTY_VALUES else str(valor) for valor in texto]

    recursos = valores("Recurso")
    logins = valores(
        find_column(list(data.columns), "Login do Técnico")
        or find_column(list(data.columns), "Login Técnico")
    )
    cadastros: list[dict[str, str]] = [{}] * len(data)
    if assets is not None:
        index = build_asset_index(assets)
        cadastros = [
            index.lookup(login) or index.lookup(recurso) or {}
            for login, recurso in zip(logins, recursos)
        ]

    def combinar(proprios: list[str], coluna: str, padrao: str = "Sem cadastro") -> list[str]:
        return [
            proprio or str(cadastro.get(coluna, "")).strip() or padrao
            for proprio, cadastro in zip(proprios, cadastros)
        ]

    vazios = [""] * len(data)
    data["_EquipeLogin"] = combinar(logins, "Login", "Não informado")
    data["_EquipeTecnico"] = [
        str(cadastro.get("Técnico", "")).strip() or recurso or "Sem cadastro"
        for recurso, cadastro in zip(recursos, cadastros)
    ]
    data["_EquipeMonitor"] = combinar(valores("Monitor"), "Monitor")
    data["_EquipeBase"] = combinar(vazios, "Base")
    data["_EquipeSituacao"] = combinar(vazios, "Situação")
    return data

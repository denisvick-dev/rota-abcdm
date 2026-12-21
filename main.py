from datetime import datetime
from io import BytesIO
import base64
from html import escape
from math import cos, log2, radians, sqrt
from pathlib import Path
import re
from runpy import run_path
from typing import Any, Callable, NamedTuple, cast
import unicodedata
from urllib.parse import urlencode, urlparse
from zipfile import BadZipFile

from openpyxl.utils.exceptions import InvalidFileException
import pandas as pd
import pydeck as pdk
import streamlit as st
from matplotlib import font_manager
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.font_manager import FontProperties
from matplotlib.patches import FancyBboxPatch

from atividades import (
    ASSET_FLAG_COLUMN,
    ASSET_JOIN_COLUMNS,
    EMPTY_VALUES,
    NOT_LISTED_LABEL,
    COMPLETION_COLORS,
    STATUS_COLORS,
    TIME_COLOR,
    add_derived_columns,
    attach_assets,
    build_asset_index,
    clean_text,
    completion_color,
    distinct_values,
    format_decimal,
    format_duration,
    format_integer,
    format_percent,
    is_missing,
    is_present,
    most_frequent_type,
    normalize_person,
    normalize_time,
    parse_time_to_minutes,
    status_groups,
    summarize_by,
    summary_csv,
    summary_table,
)
from quebra_geral import render_quebra_geral

DASHBOARD_PUBLIC_URL = "https://rota-abcdm.streamlit.app/"
REPORT_FONT_DIR = Path(__file__).with_name("assets") / "fonts"
REPORT_MONTSERRAT_REGULAR = REPORT_FONT_DIR / "Montserrat-Regular.ttf"
REPORT_MONTSERRAT_BOLD = REPORT_FONT_DIR / "Montserrat-Bold.ttf"
REPORT_ROBOTO_REGULAR = REPORT_FONT_DIR / "Roboto-Regular.ttf"
REPORT_ROBOTO_BOLD = REPORT_FONT_DIR / "Roboto-Bold.ttf"
for report_font in (
    REPORT_MONTSERRAT_REGULAR,
    REPORT_MONTSERRAT_BOLD,
    REPORT_ROBOTO_REGULAR,
    REPORT_ROBOTO_BOLD,
):
    if report_font.is_file():
        font_manager.fontManager.addfont(str(report_font))
REPORT_MONTSERRAT_FAMILY = (
    FontProperties(fname=REPORT_MONTSERRAT_REGULAR).get_name()
    if REPORT_MONTSERRAT_REGULAR.is_file()
    else "DejaVu Sans"
)
REPORT_ROBOTO_FAMILY = (
    FontProperties(fname=REPORT_ROBOTO_REGULAR).get_name()
    if REPORT_ROBOTO_REGULAR.is_file()
    else "DejaVu Sans"
)
PORTAL_FONT_THEMES = {
    "Moderna e Executiva": {
        "heading": "Manrope",
        "body": "Inter",
        "mono": "JetBrains Mono",
        "google_fonts": "Manrope:wght@400;500;600;700;800&family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600;700",
    },
    "Clássica e Limpa": {
        "heading": "Plus Jakarta Sans",
        "body": "DM Sans",
        "mono": "Fira Code",
        "google_fonts": "Plus+Jakarta+Sans:wght@400;500;600;700;800&family=DM+Sans:wght@400;500;600;700&family=Fira+Code:wght@400;500;600;700",
    },
    "Sóbria e Institucional": {
        "heading": "Montserrat",
        "body": "Open Sans",
        "mono": "Roboto Mono",
        "google_fonts": "Montserrat:wght@400;500;600;700;800&family=Open+Sans:wght@400;500;600;700&family=Roboto+Mono:wght@400;500;600;700",
    },
}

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
DATA_DIR = Path(__file__).parent / "data"
BAIXAS_FILE = DATA_DIR / "baixas.tsv"
ASSETS_FILE = DATA_DIR / "ativos.csv"
ASSETS_SHEET_URL = (
    "https://docs.google.com/spreadsheets/d/"
    "1LQKDcLshC6XSXLBVWaEYSpxrro6uydyU9pwDLc38pEg/edit?gid=1927424162#gid=1927424162"
)
ASSET_COLUMNS = [
    "RE",
    "Login",
    "Técnico",
    "Monitor",
    "U.N.",
    "Base",
    "Situação",
    "Ultima_Modificacao",
]

CHART_ROW_LIMIT = 15
TOTALE_NAVY = "#012869"
TOTALE_ORANGE = "#F37C04"
TOTALE_BLUE = "#0A48AA"
TOTALE_PALETTE = [TOTALE_NAVY, TOTALE_ORANGE, TOTALE_BLUE, "#047857", "#64748B"]
HEATMAP_PERIODS = (
    ("Manhã · 08–12", 8 * 60, 12 * 60),
    ("Tarde I · 12–15", 12 * 60, 15 * 60),
    ("Tarde II · 15–18", 15 * 60, 18 * 60),
)
# Quantidade de nomes citados no aviso de técnicos fora da lista de ativos.
UNLISTED_NAME_LIMIT = 10
# Fatias da rosca menores que esta fração não recebem o número dentro dela.
PIE_LABEL_MIN_SHARE = 0.04
PROJECTED_ORDERS_PER_TECHNICIAN = 7
# Meta corporativa de taxa de execução exibida no painel de volumetria.
VOL_EXECUTION_TARGET = 0.80
# A partir desta taxa (em %) a célula "Taxa Exec." fica verde nas tabelas.
_VOL_EXEC_GOOD_PCT = 73.0
MAP_HEIGHT = 460
# Largura estimada do mapa na tela, usada apenas para calcular o zoom inicial.
MAP_WIDTH = 980
MAP_OUTLINE_COLOR = [38, 39, 48, 255]


def normalize_header(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value.casefold())
    return "".join(char for char in normalized if not unicodedata.combining(char))


def find_column(columns: list[str], keyword: str) -> str | None:
    normalized_keyword = normalize_header(keyword)
    return next(
        (column for column in columns if normalized_keyword in normalize_header(column)),
        None,
    )


@st.cache_data(show_spinner=False)
def load_baixas() -> dict[str, tuple[str, str]]:
    reference = pd.read_csv(BAIXAS_FILE, sep="\t", dtype=str, keep_default_na=False)
    mapping: dict[str, tuple[str, str]] = {}
    for value, status in zip(reference["Cód.Baixa"], reference["Status"]):
        match = re.match(r"^\s*(\d+)\s*-\s*(.+?)\s*$", value)
        if match:
            # Mantém a primeira descrição da referência para códigos repetidos.
            mapping.setdefault(match.group(1), (match.group(2), status.strip()))
        else:
            mapping.setdefault(normalize_header(value.strip()), (value.strip(), status.strip()))
    return mapping


def baixa_label(value: str, mapping: dict[str, tuple[str, str]]) -> str:
    value = str(value).strip()
    if not value or value.casefold() in EMPTY_VALUES:
        return "Não informado"
    match = re.search(r"\b(\d{3})\b", value)
    if match and match.group(1) in mapping:
        description = mapping[match.group(1)][0]
        return f"{match.group(1)} - {description}"
    return value


def baixa_status(value: str, mapping: dict[str, tuple[str, str]]) -> str:
    value = str(value).strip()
    if not value or value.casefold() in EMPTY_VALUES:
        return "Não mapeado"
    match = re.search(r"\b(\d{3})\b", value)
    key = match.group(1) if match else normalize_header(value)
    return mapping.get(key, ("", "Não mapeado"))[1]


@st.cache_data(show_spinner=False)
def load_activities(contents: bytes, file_name: str) -> pd.DataFrame:
    file_extension = Path(file_name).suffix.casefold()
    if file_extension == ".xlsx":
        data = pd.read_excel(
            BytesIO(contents),
            dtype=str,
            keep_default_na=False,
            engine="openpyxl",
        )
    elif file_extension == ".csv":
        data = pd.read_csv(
            BytesIO(contents),
            encoding="utf-8-sig",
            dtype=str,
            keep_default_na=False,
            sep=None,
            engine="python",
        )
    else:
        raise ValueError("Formato de arquivo não suportado.")

    data.columns = [str(column).strip() for column in data.columns]
    return data


@st.cache_data(show_spinner=False)
def load_assets(contents: bytes) -> pd.DataFrame:
    data = pd.read_csv(
        BytesIO(contents),
        encoding="utf-8-sig",
        dtype=str,
        keep_default_na=False,
    )
    data.columns = [str(column).strip() for column in data.columns]
    return data


@st.cache_data(show_spinner=False)
def load_asset_snapshot() -> pd.DataFrame | None:
    """Lista de ativos incluída no painel, ou None quando ela não pode ser usada."""
    try:
        assets = load_assets(ASSETS_FILE.read_bytes())
    except (
        OSError,
        UnicodeDecodeError,
        pd.errors.ParserError,
        pd.errors.EmptyDataError,
    ):
        return None
    if any(column not in assets for column in ("Técnico", *ASSET_JOIN_COLUMNS)):
        return None
    return assets


class PreparedActivities(NamedTuple):
    """Base limpa e as colunas opcionais que o CSV tiver."""

    data: pd.DataFrame
    contract_column: str | None
    baixa_column: str | None
    removed_empty_contracts: int


def prepare_activities(activities: pd.DataFrame) -> PreparedActivities:
    """Limpa a base, descarta contratos vazios e OS suspensas e calcula os derivados."""
    cleaned = activities.copy()
    for column in REQUIRED_COLUMNS:
        if column in cleaned.columns:
            cleaned[column] = clean_text(cleaned[column])
        else:
            cleaned[column] = pd.Series("", index=cleaned.index, dtype="string")

    # Contratos sem identificação não representam uma ordem válida para este painel.
    contract_column = find_column(list(cleaned.columns), "contrato")
    removed_empty_contracts = 0
    if contract_column:
        contract_values = clean_text(cleaned[contract_column])
        cleaned[contract_column] = contract_values
        has_contract = is_present(contract_values)
        removed_empty_contracts = int((~has_contract).sum())
        cleaned = cleaned.loc[has_contract].copy()
    else:
        cleaned = cleaned.copy()

    cleaned = cleaned.loc[
        ~clean_text(cleaned["Status da Atividade"]).str.casefold().str.contains(
            "suspens", regex=False
        )
    ].copy()

    baixa_column = find_column(list(cleaned.columns), "baixa")
    if baixa_column:
        baixa_descriptions = load_baixas()
        baixa_source = clean_text(cleaned[baixa_column])
        cleaned["_Baixa"] = baixa_source.map(
            lambda value: baixa_label(str(value), baixa_descriptions)
        )
        cleaned["_StatusBaixa"] = baixa_source.map(
            lambda value: baixa_status(str(value), baixa_descriptions)
        )

    return PreparedActivities(
        add_derived_columns(cleaned),
        contract_column,
        baixa_column,
        removed_empty_contracts,
    )


def filter_activities(
    activities: pd.DataFrame,
    selections: dict[str, list[str]],
    search: str,
    searchable_columns: list[str],
) -> pd.DataFrame:
    """Aplica os filtros selecionados na barra lateral."""
    filtered = activities
    for column, values in selections.items():
        if values and column in filtered.columns:
            filtered = filtered[filtered[column].isin(values)]
    # Sem linhas, a redução linha a linha falha nas colunas de texto do pandas 3.
    search_text = search.strip()
    if filtered.empty or not search_text:
        return filtered
    existing = [column for column in searchable_columns if column in filtered.columns]
    if not existing:
        return filtered
    matches = filtered[existing].apply(
        lambda column: clean_text(column).str.contains(
            search_text, case=False, regex=False, na=False
        )
    )
    return filtered[matches.any(axis=1)]


TEAM_FILTERS = {
    "Monitor": "_EquipeMonitor",
    "Base": "_EquipeBase",
    "Situação do técnico": "_EquipeSituacao",
    "Login do técnico": "_EquipeLogin",
}


def add_team_metadata(
    activities: pd.DataFrame, assets: pd.DataFrame | None
) -> pd.DataFrame:
    """Acrescenta metadados da equipe vinculando Login do Técnico a Login."""
    data = activities.copy()
    login_column = find_column(list(data.columns), "Login do Técnico")
    if login_column is None:
        login_column = find_column(list(data.columns), "Login Técnico")

    if login_column and login_column in data.columns:
        source_logins = clean_text(data[login_column])
    else:
        source_logins = pd.Series("", index=data.index, dtype="string")
    resources = (
        clean_text(data["Recurso"])
        if "Recurso" in data.columns
        else pd.Series("", index=data.index, dtype="string")
    )

    asset_index = build_asset_index(assets) if assets is not None else None
    matched_records: list[dict[str, str] | None] = []
    for resource, raw_login in zip(resources, source_logins):
        login_key = normalize_person(raw_login)
        if asset_index is not None and login_key:
            matched_records.append(asset_index.by_login.get(login_key))
        elif asset_index is not None:
            matched_records.append(asset_index.lookup(str(resource)))
        else:
            matched_records.append(None)

    def asset_value(record: dict[str, str] | None, column: str) -> str:
        if not record:
            return ""
        value = str(record.get(column, "")).strip()
        return "" if value.casefold() in EMPTY_VALUES else value

    login_present = is_present(source_logins)
    data["_EquipeLogin"] = [
        (str(raw).strip() if bool(present) else "")
        or asset_value(record, "Login")
        or "Não informado"
        for raw, present, record in zip(source_logins, login_present, matched_records)
    ]
    data["_EquipeTecnico"] = [
        asset_value(record, "Técnico") or str(resource).strip() or "Sem cadastro"
        for resource, record in zip(resources, matched_records)
    ]
    data["_EquipeIdentificador"] = [
        login if login != "Não informado" else (str(resource).strip() or "Não informado")
        for login, resource in zip(data["_EquipeLogin"], resources)
    ]
    for output, column in (
        ("_EquipeMonitor", "Monitor"),
        ("_EquipeBase", "Base"),
        ("_EquipeSituacao", "Situação"),
    ):
        data[output] = [
            asset_value(record, column) or "Sem cadastro" for record in matched_records
        ]
    return data


def render_team_filters(
    activities: pd.DataFrame, assets_available: bool
) -> dict[str, list[str]]:
    """Filtros comuns para acompanhar a rota por equipe, cadastro e login."""
    selected: dict[str, list[str]] = {}
    with st.sidebar:
        st.header("Filtros da equipe")
        for label, column in TEAM_FILTERS.items():
            if not assets_available and column != "_EquipeLogin":
                continue
            options = sorted(
                value
                for value in activities[column].dropna().astype(str).unique()
                if value.strip() and value.casefold() not in EMPTY_VALUES
            )
            if options:
                values = st.multiselect(
                    label,
                    options,
                    key=f"equipe_{column}",
                )
                if values:
                    selected[column] = values
        if not assets_available:
            st.caption("Lista de ativos indisponível; filtros cadastrais não aparecem.")
    return selected


def chart_height(row_count: int) -> int:
    """Altura do gráfico de barras de acordo com a quantidade de categorias."""
    return min(900, max(340, 110 + 30 * row_count))


def _blend_hex(start: str, end: str, ratio: float) -> str:
    """Mistura duas cores hexadecimais (0=início, 1=fim)."""
    ratio = min(max(float(ratio), 0.0), 1.0)
    start_rgb = [int(start[i : i + 2], 16) for i in (1, 3, 5)]
    end_rgb = [int(end[i : i + 2], 16) for i in (1, 3, 5)]
    mixed = [round(a + (b - a) * ratio) for a, b in zip(start_rgb, end_rgb)]
    return "#" + "".join(f"{value:02X}" for value in mixed)


def _column_style(column: str, value: object, stripe: bool) -> str:
    """Estilo CSS por coluna/valor para dar leitura visual rápida à tabela."""
    base_bg = "#F7FAFF" if stripe else "#FFFFFF"
    text = str(value).strip()
    lowered = text.casefold()

    def style(bg: str, fg: str = "#122033", weight: int = 500) -> str:
        return (
            f"background-color: {bg}; color: {fg}; font-weight: {weight}; "
            "border-bottom: 1px solid #E6EDF5;"
        )

    # Status/cadastro textuais.
    if column == ASSET_FLAG_COLUMN:
        if lowered == "na lista":
            return style("#EAF8F1", "#166534", 700)
        if lowered == "fora da lista":
            return style("#FFF1F2", "#BE123C", 700)

    if column in {"Situação", "Situação do técnico"}:
        if lowered == "ativo":
            return style("#EAF8F1", "#166534", 700)
        if "ferias" in lowered or "férias" in lowered:
            return style("#FFF7ED", "#C2410C", 700)
        if lowered in {"afastado", "inoperante", "desligado"}:
            return style("#FEF2F2", "#B91C1C", 700)
        if lowered and lowered not in {"sem cadastro", "não informado", "nao informado"}:
            return style("#EEF4FF", "#1E3A8A", 600)

    if column in {"Carga relativa", "Faixa de carga"}:
        if lowered.startswith("alta"):
            return style("#FFF1E8", "#C2410C", 700)
        if lowered.startswith("baixa"):
            return style("#EEF4FF", "#1D4ED8", 700)
        if lowered.startswith("equilibrada"):
            return style("#ECFDF5", "#047857", 700)

    # Colunas de identidade/dimensão.
    if column in {
        "Técnico",
        "Cidade",
        "Monitor",
        "Base",
        "Data",
        "Grupo",
        "Recurso",
        "Tipo de atividade",
        "Tipo de Atividade.1",
        "Motivo",
        "Motivo de quebra",
        "_MotivoQuebra",
    }:
        return style("#F8FAFF" if stripe else "#FFFFFF", "#0F2747", 600)

    # Status (atividade / baixa / resultado).
    if column in {
        "Status",
        "Status da Atividade",
        "Grupo de status",
        "_StatusBaixa",
        "Situação da baixa",
        "Resultado",
        "_ResultadoOSError",
    }:
        if "conclu" in lowered or lowered in {"executada", "executado", "produtiva"} or ("execut" in lowered and "nao" not in lowered and "não" not in lowered):
            return style("#DCFCE7", "#166534", 700)
        if "improdut" in lowered or (("nao execut" in lowered) or ("não execut" in lowered)):
            return style("#FEE2E2", "#B91C1C", 700)
        if "pend" in lowered or "não mape" in lowered or "nao mape" in lowered:
            return style("#FEF3C7", "#B45309", 700)
        if "em rota" in lowered or lowered == "rota":
            return style("#DBEAFE", "#1D4ED8", 700)
        if "cancel" in lowered:
            return style("#F1F5F9", "#64748B", 700)
        if lowered in {"", "nan", "none", "null", "<na>", "—", "não informado", "nao informado"}:
            return style(base_bg, "#94A3B8", 500)
        return style("#F5F3FF", "#5B21B6", 600)

    # Métricas numéricas.
    numeric_value: float | None = None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            numeric_value = float(value)
        except (TypeError, ValueError):
            numeric_value = None

    if column in {"OS", "O.S. total", "Total", "Técnicos", "Cidades", "Dias analisados"}:
        if numeric_value is not None and numeric_value > 0:
            return style("#EEF4FF", "#0B3B8F", 700)
        return style(base_bg, "#64748B", 500)

    if column in {"Concluída", "O.S. executadas", "Executadas", "Executadas/dia"}:
        if numeric_value is not None and numeric_value > 0:
            return style("#EDF7F2", "#166534", 700)
        return style(base_bg, "#64748B", 500)

    if column in {"Pendente", "O.S. pendentes"}:
        if numeric_value is not None and numeric_value > 0:
            return style("#FFF7ED", "#C2410C", 700)
        return style(base_bg, "#64748B", 500)

    if column in {"Em rota"}:
        if numeric_value is not None and numeric_value > 0:
            return style("#EFF6FF", "#1D4ED8", 700)
        return style(base_bg, "#64748B", 500)

    if column in {"Outros"}:
        if numeric_value is not None and numeric_value > 0:
            return style("#F8FAFC", "#475569", 700)
        return style(base_bg, "#64748B", 500)

    if column in {"O.S. improdutivas"}:
        if numeric_value is not None and numeric_value > 0:
            return style("#FFF1F2", "#BE123C", 700)
        return style("#F0FDF4" if not stripe else "#ECF9F1", "#166534", 600)

    if column in {"O.S. avaliadas"}:
        return style("#F8FAFF" if stripe else "#FFFFFF", "#334155", 600)

    if column in {"Taxa de quebra"}:
        if numeric_value is None:
            return style(base_bg, "#64748B", 500)
        bg = _blend_hex("#F0FDF4", "#FEE2E2", min(numeric_value * 1.4, 1.0))
        fg = "#166534" if numeric_value <= 0.2 else ("#B45309" if numeric_value <= 0.4 else "#B91C1C")
        return style(bg, fg, 700)

    if column in {"Taxa de conclusão", "Conclusão (%)"}:
        if numeric_value is None:
            return style(base_bg, "#64748B", 500)
        bg = _blend_hex("#FEF3C7", "#DCFCE7", min(max(numeric_value, 0.0), 1.0))
        fg = "#92400E" if numeric_value < 0.5 else ("#166534" if numeric_value >= 0.8 else "#1D4ED8")
        return style(bg, fg, 700)

    if column in {"Índice de carga"}:
        if numeric_value is None:
            return style(base_bg, "#64748B", 500)
        if numeric_value > 1.3:
            return style("#FFF1E8", "#C2410C", 700)
        if numeric_value < 0.7:
            return style("#EEF4FF", "#1D4ED8", 700)
        return style("#ECFDF5", "#047857", 700)

    if column in {"Dias de carga alta"}:
        if numeric_value is not None and numeric_value > 0:
            return style("#FFF1E8", "#C2410C", 700)
        return style(base_bg, "#64748B", 500)

    if column in {"Dias de carga baixa"}:
        if numeric_value is not None and numeric_value > 0:
            return style("#EEF4FF", "#1D4ED8", 700)
        return style(base_bg, "#64748B", 500)

    if column in {"Tempo médio (min)", "Tempo mediano (min)", "Horas em atendimento", "Tempo médio", "Horas"}:
        if numeric_value is not None and numeric_value > 0:
            return style("#FFF7ED", "#9A3412", 600)
        return style(base_bg, "#64748B", 500)

    # Progresso (ProgressColumn) — não pintar o fundo para não brigar com a barra.
    if column == "Conclusão":
        return "background-color: transparent; color: #0F2747; font-weight: 600;"

    # IDs/códigos (texto).
    if column in {"RE", "Login", "Número da WO", "O.S.", "Contrato", "Contrato do Cliente", "Endereço", "Nº OS"}:
        if numeric_value is None:
            return style("#FBFCFE" if stripe else "#FFFFFF", "#334155", 500)

    # Contagens/projeções genéricas (numéricas).
    if numeric_value is not None:
        if column in {"Contratos", "Total de tarefas", "Projeção contratos", "Projeção total de tarefas", "O.S./dia ativo"}:
            if numeric_value > 0:
                return style("#EEF4FF", "#0B3B8F", 700)
            return style(base_bg, "#64748B", 500)
        if numeric_value > 0:
            return style("#F5F8FF" if stripe else "#FAFCFF", "#1E3A5F", 600)
        return style(base_bg, "#94A3B8", 500)

    if lowered in {"nan", "none", "null", "<na>", "—", "não informado", "nao informado", "sem cadastro", "sem data"}:
        return style(base_bg, "#94A3B8", 500)

    return style(base_bg, "#122033", 500)


def render_professional_dataframe(
    data: pd.DataFrame,
    *,
    alt: str,
    height: int | None = None,
    column_config: dict[str, Any] | None = None,
    highlight_column: str | None = None,
    custom_style: Callable[[str, object, bool], str] | None = None,
    total_row_column: str | None = None,
    total_row_label: str | None = None,
) -> None:
    """Renderiza uma tabela com cabeçalho Totale, linhas alternadas e foco visual.

    `custom_style` substitui a regra automática de cores por célula e
    `total_row_column`/`total_row_label` destacam a linha de total geral.
    """
    display_data = data.reset_index(drop=True)
    cell_styles = pd.DataFrame("", index=display_data.index, columns=display_data.columns)
    style_fn = custom_style or _column_style
    total_position = (
        display_data.columns.get_loc(total_row_column)
        if total_row_column in display_data.columns
        else None
    )

    progress_columns: set[str] = set()
    for column, config in (column_config or {}).items():
        if isinstance(config, dict):
            type_config = config.get("type_config", {})
            if isinstance(type_config, dict) and type_config.get("type") == "progress":
                progress_columns.add(column)
        elif config.__class__.__name__ == "ProgressColumn":
            progress_columns.add(column)

    for row_index in range(len(display_data)):
        is_total_row = (
            total_position is not None
            and total_row_label is not None
            and str(display_data.iat[row_index, total_position]).strip()
            == total_row_label
        )
        stripe = row_index % 2 == 1
        for col_index, column in enumerate(display_data.columns):
            if column in progress_columns:
                cell_styles.iat[row_index, col_index] = (
                    "background-color: transparent; color: #0F2747; font-weight: 600;"
                )
                continue
            if is_total_row:
                cell_styles.iat[row_index, col_index] = (
                    "background-color: #F1F5F9; color: #0F2747; font-weight: 800; "
                    "border-bottom: 1px solid #E6EDF5;"
                )
                continue
            value = display_data.iat[row_index, col_index]
            cell_styles.iat[row_index, col_index] = style_fn(column, value, stripe)

    # Compatibilidade: destaque explícito (além da regra automática).
    if highlight_column is not None and highlight_column in display_data.columns:
        highlight_position = list(display_data.columns).index(highlight_column)
        for row_index, value in enumerate(display_data[highlight_column].astype(str)):
            lowered = value.casefold()
            if lowered.startswith("alta"):
                cell_styles.iat[row_index, highlight_position] = (
                    "background-color: #FFF1E8; color: #C2410C; font-weight: 700; "
                    "border-bottom: 1px solid #FED7AA;"
                )
            elif lowered.startswith("baixa"):
                cell_styles.iat[row_index, highlight_position] = (
                    "background-color: #EEF4FF; color: #1D4ED8; font-weight: 700; "
                    "border-bottom: 1px solid #BFDBFE;"
                )
            elif lowered.startswith("equilibrada"):
                cell_styles.iat[row_index, highlight_position] = (
                    "background-color: #ECFDF5; color: #047857; font-weight: 700; "
                    "border-bottom: 1px solid #A7F3D0;"
                )

    styled = (
        display_data.style.apply(lambda _: cell_styles, axis=None)
        .set_table_styles(
            [
                {
                    "selector": "th",
                    "props": [
                        ("background-color", TOTALE_NAVY),
                        ("color", "#FFFFFF"),
                        ("font-weight", "700"),
                        ("border-bottom", f"3px solid {TOTALE_ORANGE}"),
                        ("border-right", "1px solid rgba(255,255,255,0.12)"),
                        ("padding", "10px 12px"),
                        ("font-size", "13px"),
                        ("text-transform", "none"),
                    ],
                },
                {
                    "selector": "td",
                    "props": [
                        ("border-bottom", "1px solid #E6EDF5"),
                        ("border-right", "1px solid #F1F5F9"),
                        ("padding", "8px 12px"),
                        ("vertical-align", "middle"),
                        ("font-size", "13px"),
                    ],
                },
                {
                    "selector": "tbody tr:hover td",
                    "props": [
                        ("filter", "brightness(0.985)"),
                    ],
                },
            ],
            overwrite=False,
        )
        .set_properties(**{"white-space": "nowrap"})
    )

    dataframe_options: dict[str, Any] = {
        "hide_index": True,
        "width": "stretch",
        "column_config": column_config,
        "alt": alt,
    }
    if height is not None:
        dataframe_options["height"] = height
    st.dataframe(styled, **dataframe_options)


def completion_rate(summary: pd.DataFrame) -> float:
    total = int(summary["Total"].sum())
    return float(summary["Concluída"].sum()) / total if total else 0.0


def mean_duration(summary: pd.DataFrame) -> float:
    timed_count = int(summary["OS com horário"].sum())
    if not timed_count:
        return float("nan")
    return float(summary["Horas em atendimento"].sum()) * 60 / timed_count


def timing_help(summary: pd.DataFrame) -> str:
    timed_count = int(summary["OS com horário"].sum())
    total = int(summary["Total"].sum())
    return (
        f"Considera {format_integer(timed_count)} de {format_integer(total)} OS "
        "com início e fim preenchidos."
    )


def status_chart(summary: pd.DataFrame, category_label: str) -> dict:
    """Barras empilhadas com a quantidade de OS por grupo de status."""
    return {
        "color": TOTALE_PALETTE,
        "dataset": {"source": summary[[category_label, *status_groups(summary)]]},
        "tooltip": {
            "trigger": "axis",
            "axisPointer": {"type": "shadow"},
            "valueFormatter": "%d",
        },
        "legend": {"bottom": 0},
        "grid": {"left": 12, "right": 28, "top": 12, "bottom": 40, "containLabel": True},
        "xAxis": {"type": "value", "minInterval": 1},
        "yAxis": {
            "type": "category",
            "inverse": True,
            "axisLabel": {"width": 170, "overflow": "truncate"},
        },
        "series": [
            {
                "name": group,
                "type": "bar",
                "stack": "total",
                "color": STATUS_COLORS[group],
                "encode": {"x": group, "y": category_label},
            }
            for group in status_groups(summary)
        ],
    }


def duration_chart(summary: pd.DataFrame, category_label: str) -> dict:
    """Barras com o tempo médio de atendimento em minutos."""
    return {
        "color": TOTALE_PALETTE,
        "dataset": {
            "source": summary[[category_label, "Tempo médio (min)"]].round()
        },
        "tooltip": {
            "trigger": "axis",
            "axisPointer": {"type": "shadow"},
            "valueFormatter": "%d",
        },
        "grid": {"left": 12, "right": 56, "top": 12, "bottom": 12, "containLabel": True},
        "xAxis": {"type": "value", "axisLabel": {"formatter": "%.0f min"}},
        "yAxis": {
            "type": "category",
            "inverse": True,
            "axisLabel": {"width": 170, "overflow": "truncate"},
        },
        "series": [
            {
                "name": "Tempo médio (min)",
                "type": "bar",
                "color": TIME_COLOR,
                "encode": {"x": "Tempo médio (min)", "y": category_label},
                "label": {"show": True, "position": "right", "formatter": "%.0f min"},
            }
        ],
    }


def completion_chart(summary: pd.DataFrame, category_label: str) -> dict:
    """Barras com a taxa de conclusão, coloridas da menor para a maior."""
    data = summary[[category_label, "Conclusão"]].assign(
        Conclusão=summary["Conclusão"] * 100
    )
    return {
        "color": TOTALE_PALETTE,
        "dataset": {"source": data},
        "tooltip": {
            "trigger": "axis",
            "axisPointer": {"type": "shadow"},
            "valueFormatter": "%.0f%%",
        },
        "grid": {"left": 12, "right": 56, "top": 12, "bottom": 12, "containLabel": True},
        "xAxis": {
            "type": "value",
            "min": 0,
            "max": 100,
            "axisLabel": {"formatter": "%.0f%%"},
        },
        "yAxis": {
            "type": "category",
            "inverse": True,
            "axisLabel": {"width": 170, "overflow": "truncate"},
        },
        "visualMap": {
            "type": "continuous",
            "min": 0,
            "max": 100,
            "dimension": "Conclusão",
            "inRange": {"color": list(COMPLETION_COLORS)},
            "show": False,
        },
        "series": [
            {
                "name": "Conclusão",
                "type": "bar",
                "encode": {"x": "Conclusão", "y": category_label},
                "label": {"show": True, "position": "right", "formatter": "%.0f%%"},
            }
        ],
    }


def fit_zoom(latitude_span: float, longitude_span: float, latitude: float) -> float:
    """Zoom que enquadra os pontos do mapa, com folga ao redor."""
    latitude_fraction = max(latitude_span, 0.01) / 360 / cos(radians(latitude))
    longitude_fraction = max(longitude_span, 0.01) / 360
    # O deck.gl mede o mundo em blocos de 512 px: cada zoom dobra esse tamanho.
    zoom_latitude = log2(0.75 * MAP_HEIGHT / (latitude_fraction * 512))
    zoom_longitude = log2(0.75 * MAP_WIDTH / (longitude_fraction * 512))
    return max(4.0, min(16.5, zoom_latitude, zoom_longitude))


def coordinate_columns(columns: list[str]) -> tuple[str | None, str | None]:
    """Encontra colunas de latitude/longitude com nomes PT ou EN comuns."""
    latitude_tokens = {"lat", "latitude", "latitud"}
    longitude_tokens = {"lon", "lng", "long", "longitude", "longitud"}
    coordinate_context = {"coord", "coordenada", "coordinate", "gps"}
    latitude_column = None
    longitude_column = None
    for column in columns:
        tokens = set(re.findall(r"[a-z0-9]+", normalize_header(str(column))))
        is_coordinate_pair = bool(tokens & coordinate_context)
        if latitude_column is None and (
            tokens & latitude_tokens or (is_coordinate_pair and "y" in tokens)
        ):
            latitude_column = column
        if longitude_column is None and (
            tokens & longitude_tokens or (is_coordinate_pair and "x" in tokens)
        ):
            longitude_column = column
    return latitude_column, longitude_column


def address_map(
    activities: pd.DataFrame,
    latitude_column: str,
    longitude_column: str,
) -> tuple[pdk.Deck | None, int]:
    """Mapa de pontos por endereço, com volume e conclusão da rota."""
    address_column = find_column(list(activities.columns), "Endereço")
    if address_column is None:
        return None, 0

    located = activities.copy()
    located["_latitude"] = pd.to_numeric(
        clean_text(located[latitude_column]).str.replace(",", ".", regex=False),
        errors="coerce",
    )
    located["_longitude"] = pd.to_numeric(
        clean_text(located[longitude_column]).str.replace(",", ".", regex=False),
        errors="coerce",
    )
    addresses = clean_text(located[address_column])
    has_address = is_present(addresses)
    valid_coordinates = (
        located["_latitude"].between(-90, 90)
        & located["_longitude"].between(-180, 180)
    )
    valid_rows = has_address & valid_coordinates
    missing_coordinates = int((has_address & ~valid_coordinates).sum())
    located = located.loc[valid_rows].copy()
    if located.empty:
        return None, missing_coordinates
    located = prepare_dashboard_orders(located)
    if located.empty:
        return None, missing_coordinates

    address_key = address_column
    group_columns = [address_key, "Cidade", "_latitude", "_longitude"]
    records: list[dict[str, object]] = []
    for (address, city, latitude, longitude), group in located.groupby(
        group_columns, sort=False, dropna=False
    ):
        total = count_orders(group)
        completed = count_orders(
            group,
            group["Grupo de status"].eq("Concluída"),
        )
        completion = completed / total if total else 0.0
        technicians = escape(", ".join(group["_EquipeTecnico"].drop_duplicates()))
        monitors = escape(", ".join(group["_EquipeMonitor"].drop_duplicates()))
        records.append(
            {
                "endereco": escape(str(address)),
                "cidade": escape(str(city)),
                "tecnico": technicians,
                "monitor": monitors,
                "total": total,
                "conclusao": completion,
                "latitude": float(cast(Any, latitude)),
                "longitude": float(cast(Any, longitude)),
            }
        )

    points = pd.DataFrame(records)
    if points.empty:
        return None, missing_coordinates
    largest = max(int(points["total"].max()), 1)
    points["total_texto"] = points["total"].map(format_integer)
    points["raio"] = 45 + (260 - 45) * (points["total"] / largest).map(sqrt)
    points["cor"] = [completion_color(rate) + [205] for rate in points["conclusao"]]

    latitude = float(points["latitude"].min() + points["latitude"].max()) / 2
    longitude = float(points["longitude"].min() + points["longitude"].max()) / 2
    zoom = fit_zoom(
        float(points["latitude"].max() - points["latitude"].min()),
        float(points["longitude"].max() - points["longitude"].min()),
        latitude,
    )
    circles = pdk.Layer(
        "ScatterplotLayer",
        data=points,
        get_position="[longitude, latitude]",
        get_radius="raio",
        get_fill_color="cor",
        get_line_color=MAP_OUTLINE_COLOR,
        radius_min_pixels=5,
        line_width_min_pixels=1,
        stroked=True,
        filled=True,
        pickable=True,
        auto_highlight=True,
        highlight_color=[255, 255, 255, 70],
    )
    deck = pdk.Deck(
        layers=[circles],
        initial_view_state=pdk.ViewState(
            latitude=latitude, longitude=longitude, zoom=zoom, pitch=0
        ),
        map_provider="carto",
        map_style="light",
        tooltip=cast(Any, {
            "html": (
                "<b>{endereco}</b><br>{cidade}<br>Técnico: {tecnico}<br>"
                "Monitor: {monitor}<br>O.S.: {total_texto}"
            ),
            "style": {
                "backgroundColor": "#012869",
                "color": "#FFFFFF",
                "fontSize": "13px",
                "padding": "8px 10px",
            },
        }),
    )
    return deck, missing_coordinates


def summary_column_config(group_label: str, width: int) -> dict:
    """Larguras fixas para o resumo caber na tela sem rolagem horizontal."""
    return {
        group_label: st.column_config.TextColumn(group_label, width=width, pinned=True),
        "OS": st.column_config.NumberColumn(
            "OS",
            format="localized",
            width=52,
            help="Quantidade de OS no recorte atual.",
        ),
        "Concluída": st.column_config.NumberColumn("Concluída", format="localized", width=78),
        "Pendente": st.column_config.NumberColumn("Pendente", format="localized", width=76),
        "Em rota": st.column_config.NumberColumn("Em rota", format="localized", width=64),
        "Outros": st.column_config.NumberColumn("Outros", format="localized", width=60),
        "Conclusão": st.column_config.ProgressColumn(
            "Conclusão",
            format="percent",
            min_value=0,
            max_value=1,
            color=STATUS_COLORS["Concluída"],
            width=96,
            help="OS concluídas ÷ total de OS.",
        ),
        "Tempo médio": st.column_config.TextColumn(
            "Tempo médio",
            alignment="right",
            width=100,
            help="Média das OS com início e fim preenchidos, em horas e minutos.",
        ),
        "Horas": st.column_config.TextColumn(
            "Horas",
            alignment="right",
            width=54,
            help="Soma das durações das OS com início e fim preenchidos, em horas e minutos.",
        ),
    }


def asset_column_config() -> dict:
    """Colunas cadastrais que o resumo por técnico recebe da lista de ativos."""
    return {
        ASSET_FLAG_COLUMN: st.column_config.TextColumn(
            ASSET_FLAG_COLUMN,
            width=104,
            help="Indica se o técnico aparece na lista de ativos.",
        ),
        "RE": st.column_config.TextColumn("RE", width=56),
        "Login": st.column_config.TextColumn("Login", width=72),
        "Monitor": st.column_config.TextColumn("Monitor", width=134),
        "Base": st.column_config.TextColumn("Base", width=96),
        "Situação": st.column_config.TextColumn("Situação", width=84),
    }


def unlisted_message(names: list[str]) -> str:
    """Aviso com os técnicos das OS que não aparecem na lista de ativos."""
    shown = ", ".join(names[:UNLISTED_NAME_LIMIT])
    if len(names) > UNLISTED_NAME_LIMIT:
        shown += f" e mais {format_integer(len(names) - UNLISTED_NAME_LIMIT)}"
    if len(names) == 1:
        return f"1 técnico com OS não está na lista de ativos: {shown}."
    return f"{format_integer(len(names))} técnicos com OS não estão na lista de ativos: {shown}."


def render_upload_sidebar():
    """Sidebar das páginas compartilhadas: arquivo de atividades enviado manualmente."""
    with st.sidebar:
        st.subheader("Base de dados", icon=":material/upload_file:")
        st.caption("O mesmo arquivo é usado nas duas abas.")
        uploaded_file = st.file_uploader(
            "Arquivo CSV ou XLSX",
            type=["csv", "xlsx"],
            help="Selecione o arquivo de atividades para usar em Atividades e em Acompanhamento e projeção.",
            key="shared_activities_csv",
        )
    return uploaded_file


def render_assets_page() -> None:
    st.title("Lista de ativos", icon=":material/groups:")
    st.caption("Técnicos, logins, bases e situação cadastral da operação.")
    uploaded_assets = st.file_uploader(
        "Atualizar lista com um CSV",
        type=["csv"],
        help="Envie a exportação mais recente da aba Ativos da planilha vinculada.",
        key="assets_csv_uploader",
    )
    if uploaded_assets:
        contents = uploaded_assets.getvalue()
        source_name = uploaded_assets.name
    else:
        contents = ASSETS_FILE.read_bytes()
        source_name = "snapshot incluído no painel"

    try:
        assets = load_assets(contents)
    except (UnicodeDecodeError, pd.errors.ParserError, pd.errors.EmptyDataError) as error:
        st.error(f"Não foi possível interpretar a lista de ativos: {error}")
        st.stop()

    missing_asset_columns = [column for column in ASSET_COLUMNS if column not in assets]
    if missing_asset_columns:
        st.error(
            "O CSV não contém as colunas esperadas para a lista de ativos: "
            + ", ".join(missing_asset_columns)
        )
        st.stop()

    for column in ASSET_COLUMNS:
        if column in assets.columns:
            assets[column] = clean_text(assets[column])

    status_key = assets["Situação"].map(normalize_header)
    totals = {
        "Cadastrados": len(assets),
        "Ativos": int(status_key.eq("ativo").sum()),
        "Em férias": int(status_key.eq("ferias").sum()),
        "Afastados / inoperantes": int(status_key.isin(["afastado", "inoperante"]).sum()),
    }
    metric_columns = st.columns(4)
    asset_accents = ["navy", "green", "orange", "red"]
    for column, (label, value), accent in zip(
        metric_columns, totals.items(), asset_accents
    ):
        with column:
            render_totale_metric_card(
                label,
                f"{value:,}".replace(",", "."),
                accent=accent,
            )

    situations = sorted(value for value in assets["Situação"].unique() if value)
    default_situations = [value for value in situations if normalize_header(value) == "ativo"]
    bases = sorted(value for value in assets["Base"].unique() if value)
    units = sorted(value for value in assets["U.N."].unique() if value)
    monitors = sorted(value for value in assets["Monitor"].unique() if value)

    with st.sidebar:
        st.subheader("Filtros", icon=":material/tune:")
        st.caption("Refine a lista de técnicos")
        selected_situations = st.multiselect(
            "Situação",
            situations,
            default=default_situations,
            key="assets_situations",
        )
        selected_bases = st.multiselect("Base", bases, key="assets_bases")
        selected_units = st.multiselect("U.N.", units, key="assets_units")
        selected_monitors = st.multiselect(
            "Monitor", monitors, key="assets_monitors"
        )
        asset_search = st.text_input(
            "Buscar técnico, RE ou login",
            placeholder="Nome, RE ou login",
            type="search",
            key="assets_search",
        )
        st.button(
            "Limpar filtros",
            icon=":material/restart_alt:",
            type="tertiary",
            key="reset_assets_filters",
            on_click=lambda: (
                st.session_state.update(
                    {
                        "assets_situations": default_situations,
                        "assets_bases": [],
                        "assets_units": [],
                        "assets_monitors": [],
                        "assets_search": "",
                    }
                )
            ),
        )

    filtered_assets = assets
    if selected_situations:
        filtered_assets = filtered_assets[
            filtered_assets["Situação"].isin(selected_situations)
        ]
    if selected_bases:
        filtered_assets = filtered_assets[filtered_assets["Base"].isin(selected_bases)]
    if selected_units:
        filtered_assets = filtered_assets[filtered_assets["U.N."].isin(selected_units)]
    if selected_monitors:
        filtered_assets = filtered_assets[filtered_assets["Monitor"].isin(selected_monitors)]
    if asset_search.strip():
        search_columns = ["RE", "Login", "Técnico", "Monitor"]
        search_term = normalize_header(asset_search.strip())
        matches = filtered_assets[search_columns].apply(
            lambda column: column.map(normalize_header).str.contains(
                search_term, regex=False
            )
        )
        filtered_assets = filtered_assets[matches.any(axis=1)]

    st.caption(
        f"Fonte: {source_name} · {len(filtered_assets)} de {len(assets)} registros"
        f" · [Abrir planilha original]({ASSETS_SHEET_URL})"
    )
    asset_labels = {
        "RE": "RE",
        "Login": "Login",
        "Técnico": "Técnico",
        "Monitor": "Monitor",
        "U.N.": "Unidade de negócio",
        "Base": "Base",
        "Situação": "Situação",
        "Ultima_Modificacao": "Última modificação",
    }
    asset_table = filtered_assets[ASSET_COLUMNS].rename(columns=asset_labels)
    render_professional_dataframe(
        asset_table,
        height=560,
        column_config={
            "RE": st.column_config.TextColumn("RE", width="small"),
            "Login": st.column_config.TextColumn("Login", width="medium"),
            "Técnico": st.column_config.TextColumn("Técnico", width="large", pinned=True),
            "Monitor": st.column_config.TextColumn("Monitor", width="medium"),
            "Unidade de negócio": st.column_config.TextColumn("Unidade de negócio", width="medium"),
            "Base": st.column_config.TextColumn("Base", width="medium"),
            "Situação": st.column_config.TextColumn("Situação", width="medium"),
            "Última modificação": st.column_config.TextColumn("Última modificação", width="medium"),
        },
        alt="Lista de técnicos filtrada por situação, base, unidade e monitor",
    )
    st.download_button(
        "Baixar lista filtrada",
        data=asset_table.to_csv(index=False).encode("utf-8-sig"),
        file_name="lista_de_ativos_filtrada.csv",
        mime="text/csv",
        icon=":material/download:",
    )


def eligible_projection_activities(activities: pd.DataFrame) -> pd.DataFrame:
    """Remove retornos, cancelamentos e atividades suspensas da volumetria."""
    status_key = activities["Status da Atividade"].map(normalize_header)
    os_type_column = find_column(list(activities.columns), "Tipo de OS")
    os_type_key = (
        activities[os_type_column].map(normalize_header)
        if os_type_column
        else pd.Series("", index=activities.index, dtype="string")
    )
    excluded = status_key.map(
        lambda value: isinstance(value, str)
        and any(
            marker in value
            for marker in ("cancel", "retorn", "suspens", "nao conclu")
        )
    ) | os_type_key.isin({"cancelado", "saiu do toa", "retorno"})
    return activities.loc[~excluded].copy()


def volume_counts(
    frame: pd.DataFrame, contract_column: str | None
) -> dict[str, int]:
    """Métricas observadas e estimadas com base no número de técnicos do upload."""
    order_count = len(entity_set(frame, "Número da WO"))
    technician_count = len(entity_set(frame, "Recurso"))
    contract_count = (
        len(entity_set(frame, contract_column)) if contract_column else 0
    )
    projected_orders = technician_count * PROJECTED_ORDERS_PER_TECHNICIAN
    orders_per_contract = contract_count / order_count if order_count else 0
    return {
        "Técnicos": technician_count,
        "Contratos": contract_count,
        "Total de tarefas": order_count,
        "Projeção contratos": round(projected_orders * orders_per_contract),
        "Projeção total de tarefas": projected_orders,
    }


def volume_status_frame(day: pd.DataFrame) -> pd.DataFrame:
    """Classifica cada registro do dia como executado, improdutivo ou pendente."""
    data = day.copy()
    status_key = data["Status da Atividade"].map(normalize_header)
    os_type_column = find_column(list(data.columns), "Tipo de OS")
    os_type_key = (
        data[os_type_column].map(normalize_header)
        if os_type_column
        else pd.Series("", index=data.index, dtype="string")
    )
    baixa_key = (
        data["_StatusBaixa"].map(normalize_header)
        if "_StatusBaixa" in data.columns
        else pd.Series("", index=data.index, dtype="string")
    )
    data["_Improdutiva"] = (
        baixa_key.eq("nao executada")
        | os_type_key.eq("improdutiva")
        | status_key.str.contains("improdutiv", regex=False)
    )
    data["_Executada"] = (
        baixa_key.eq("executada")
        | os_type_key.eq("produtiva")
        | status_key.str.contains("conclu|execut", regex=True)
    ) & ~data["_Improdutiva"]
    data["_Pendente"] = ~(data["_Executada"] | data["_Improdutiva"])
    data["_ResultadoVol"] = "Pendente"
    data.loc[data["_Improdutiva"], "_ResultadoVol"] = "Não executada"
    data.loc[data["_Executada"], "_ResultadoVol"] = "Executada"
    return data


def volume_day_orders(classified_day: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por O.S. do dia, com prioridade executada > improdutiva > pendente."""
    orders = classified_day.assign(
        _VolPrioridade=classified_day["_Executada"].astype(int) * 2
        + classified_day["_Improdutiva"].astype(int)
    )
    orders = orders.sort_values("_VolPrioridade", ascending=False, kind="stable")
    orders = orders.drop_duplicates("Número da WO", keep="first")
    orders = orders.drop(columns="_VolPrioridade")
    work_orders = clean_text(orders["Número da WO"])
    return orders.loc[is_present(work_orders)].copy()


def volume_metrics_for(orders: pd.DataFrame, technicians: int) -> dict[str, float]:
    """Indicadores do painel de volumetria para um recorte de O.S. e técnicos.

    A projeção final extrapola a taxa de execução atual (executadas sobre
    baixadas) para todas as O.S. alocadas do recorte.
    """
    total = count_orders(orders)
    executed = count_orders(orders, orders["_Executada"])
    unproductive = count_orders(orders, orders["_Improdutiva"])
    pending = count_orders(orders, orders["_Pendente"])
    decided = executed + unproductive
    exec_rate = executed / decided if decided else 0.0
    break_rate_value = unproductive / decided if decided else 0.0
    projection = round(total * exec_rate)
    return {
        "total": total,
        "executed": executed,
        "unproductive": unproductive,
        "pending": pending,
        "decided": decided,
        "exec_rate": exec_rate,
        "break_rate": break_rate_value,
        "projection": projection,
        "technicians": technicians,
        "orders_per_tech": total / technicians if technicians else 0.0,
        "exec_per_tech": executed / technicians if technicians else 0.0,
        "unproductive_per_tech": unproductive / technicians if technicians else 0.0,
        "pending_per_tech": pending / technicians if technicians else 0.0,
        "projection_per_tech": projection / technicians if technicians else 0.0,
    }


def _vol_dominant_value(frame: pd.DataFrame, column: str) -> str:
    """Valor mais comum preenchido de uma coluna do recorte."""
    if column not in frame.columns or frame.empty:
        return ""
    values = clean_text(frame[column])
    values = values[is_present(values)]
    if values.empty:
        return ""
    return str(values.mode(dropna=True).iloc[0])


def _vol_base_label(base_value: object) -> str:
    """Rótulo curto da região da base (NET-ABCDM → ABCDM)."""
    value = str(base_value or "").strip()
    upper = value.upper()
    for prefix in ("NET-", "NET ", "VT-"):
        if upper.startswith(prefix):
            value = value[len(prefix) :].strip()
            break
    return value or "ABCDM"


def _vol_parse_number(value: object) -> float | None:
    """Lê números exibidos nas tabelas (aceita 1.234,5 e 73,2%)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().rstrip("%")
    if not text:
        return None
    try:
        return float(text.replace(".", "").replace(",", "."))
    except ValueError:
        return None


def _vol_table_style(column: str, value: object, stripe: bool) -> str:
    """Estilo por célula das tabelas de volumetria (padrão do painel TOTALE)."""
    base_bg = "#F7FAFF" if stripe else "#FFFFFF"

    def style(bg: str, fg: str = "#122033", weight: int = 500) -> str:
        return (
            f"background-color: {bg}; color: {fg}; font-weight: {weight}; "
            "border-bottom: 1px solid #E6EDF5;"
        )

    numeric_value = _vol_parse_number(value)

    if column in {"Monitor", "Técnico"}:
        return style("#F8FAFF" if stripe else "#FFFFFF", "#0F2747", 600)
    if column == "Região":
        return style(base_bg, "#334155", 600)
    if column == "Executadas":
        if numeric_value:
            return style("#FEF3C7", "#92400E", 700)
        return style(base_bg, "#64748B", 500)
    if column == "Total Alocado":
        if numeric_value:
            return style("#DCFCE7", "#166534", 700)
        return style(base_bg, "#64748B", 500)
    if column == "Taxa Exec.":
        if numeric_value is None:
            return style(base_bg, "#64748B", 500)
        # Referência visual do painel: a partir de 73% a taxa fica verde.
        if numeric_value >= _VOL_EXEC_GOOD_PCT:
            return style("#DCFCE7", "#166534", 700)
        return style("#FEE2E2", "#B91C1C", 700)
    if column == "Taxa Quebra":
        if numeric_value:
            return style("#FEE2E2", "#B91C1C", 700)
        return style(base_bg, "#64748B", 500)
    if column == "Projeção":
        if numeric_value:
            return style(base_bg, "#012869", 800)
        return style(base_bg, "#64748B", 500)
    if column == "% da Meta":
        if numeric_value is None:
            return style(base_bg, "#64748B", 500)
        ratio = min(max(numeric_value / 100, 0.0), 1.0)
        bg = _blend_hex("#FEE2E2", "#DCFCE7", ratio)
        if numeric_value >= 80:
            fg = "#166534"
        elif numeric_value >= 60:
            fg = "#1D4ED8"
        else:
            fg = "#B91C1C"
        return style(bg, fg, 700)
    if column in {"Não Exec.", "Pendentes", "Baixadas", "Técnicos", "OS/Técnico", "Exec/Técnico"}:
        if numeric_value:
            return style(base_bg, "#1E3A5F", 600)
        return style(base_bg, "#94A3B8", 500)
    return style(base_bg)


VOL_TEAM_COLUMNS = [
    "Região",
    "Monitor",
    "Executadas",
    "Não Exec.",
    "Pendentes",
    "Baixadas",
    "Total Alocado",
    "Taxa Exec.",
    "Taxa Quebra",
    "Projeção",
    "Técnicos",
    "OS/Técnico",
    "Exec/Técnico",
]

VOL_TECHNICIAN_COLUMNS = [
    "Região",
    "Técnico",
    "Monitor",
    "Executadas",
    "Não Exec.",
    "Pendentes",
    "Baixadas",
    "Total Alocado",
    "Taxa Exec.",
    "Taxa Quebra",
    "Projeção",
    "OS/Técnico",
    "Exec/Técnico",
    "% da Meta",
]


def _vol_team_row(region: str, name: str, metrics: dict[str, float]) -> dict[str, object]:
    """Linha da tabela de volumetria com valores formatados no padrão brasileiro."""
    return {
        "Região": region or "—",
        "Monitor": name,
        "Executadas": metrics["executed"],
        "Não Exec.": metrics["unproductive"],
        "Pendentes": metrics["pending"],
        "Baixadas": metrics["decided"],
        "Total Alocado": metrics["total"],
        "Taxa Exec.": format_percent(metrics["exec_rate"]),
        "Taxa Quebra": format_percent(metrics["break_rate"]),
        "Projeção": metrics["projection"],
        "Técnicos": metrics["technicians"],
        "OS/Técnico": format_decimal(metrics["orders_per_tech"]),
        "Exec/Técnico": format_decimal(metrics["exec_per_tech"]),
    }


def volumetry_equipes_table(
    classified_day: pd.DataFrame, day_orders: pd.DataFrame
) -> pd.DataFrame:
    """Volumetria consolidada por monitor, com a linha TOTAL GERAL ao final."""
    technicians_by_monitor = {
        monitor: len(entity_set(group, "Recurso"))
        for monitor, group in classified_day.groupby(
            "_EquipeMonitor", dropna=False, sort=False
        )
    }
    rows: list[dict[str, object]] = []
    for monitor, group in day_orders.groupby("_EquipeMonitor", dropna=False, sort=False):
        metrics = volume_metrics_for(group, technicians_by_monitor.get(monitor, 0))
        rows.append(
            _vol_team_row(
                _vol_base_label(_vol_dominant_value(group, "_EquipeBase")),
                str(monitor),
                metrics,
            )
        )
    if not rows:
        return pd.DataFrame(columns=VOL_TEAM_COLUMNS)
    rows.sort(key=lambda row: (-int(row["Total Alocado"]), str(row["Monitor"])))
    overall = volume_metrics_for(day_orders, len(entity_set(classified_day, "Recurso")))
    rows.append(_vol_team_row("", "TOTAL GERAL", overall))
    return pd.DataFrame(rows, columns=VOL_TEAM_COLUMNS)


def _vol_technician_row(
    region: str, technician: str, monitor: str, metrics: dict[str, float]
) -> dict[str, object]:
    """Linha da tabela de volumetria por técnico."""
    goal_share = (
        metrics["exec_per_tech"] / PROJECTED_ORDERS_PER_TECHNICIAN
        if PROJECTED_ORDERS_PER_TECHNICIAN
        else 0.0
    )
    return {
        "Região": region or "—",
        "Técnico": technician,
        "Monitor": monitor or "—",
        "Executadas": metrics["executed"],
        "Não Exec.": metrics["unproductive"],
        "Pendentes": metrics["pending"],
        "Baixadas": metrics["decided"],
        "Total Alocado": metrics["total"],
        "Taxa Exec.": format_percent(metrics["exec_rate"]),
        "Taxa Quebra": format_percent(metrics["break_rate"]),
        "Projeção": metrics["projection"],
        "OS/Técnico": format_decimal(metrics["orders_per_tech"]),
        "Exec/Técnico": format_decimal(metrics["exec_per_tech"]),
        "% da Meta": format_percent(goal_share),
    }


def volumetry_technicians_table(
    classified_day: pd.DataFrame, day_orders: pd.DataFrame
) -> pd.DataFrame:
    """Volumetria por técnico com monitor vinculado e linha TOTAL GERAL."""
    rows: list[dict[str, object]] = []
    for technician, group in day_orders.groupby("_EquipeTecnico", dropna=False, sort=False):
        metrics = volume_metrics_for(group, 1)
        rows.append(
            _vol_technician_row(
                _vol_base_label(_vol_dominant_value(group, "_EquipeBase")),
                str(technician),
                _vol_dominant_value(group, "_EquipeMonitor"),
                metrics,
            )
        )
    if not rows:
        return pd.DataFrame(columns=VOL_TECHNICIAN_COLUMNS)
    rows.sort(key=lambda row: (-int(row["Total Alocado"]), str(row["Técnico"])))
    overall = volume_metrics_for(day_orders, len(entity_set(classified_day, "Recurso")))
    rows.append(_vol_technician_row("", "TOTAL GERAL", "", overall))
    return pd.DataFrame(rows, columns=VOL_TECHNICIAN_COLUMNS)


def volumetry_base_table(
    classified_day: pd.DataFrame, contract_column: str | None
) -> pd.DataFrame:
    """Base do dia consolidada em colunas amigáveis para consulta e exportação."""
    selected_columns = [
        "Número da WO",
        "Recurso",
        "_EquipeMonitor",
        "_EquipeBase",
        "Status da Atividade",
    ]
    if contract_column:
        selected_columns.insert(1, contract_column)
    if "_Baixa" in classified_day.columns:
        selected_columns.append("_Baixa")
    selected_columns.extend(
        column for column in ("Cidade", "Endereço", "Início", "Fim") if column in classified_day.columns
    )
    selected_columns.append("_ResultadoVol")

    table = classified_day[selected_columns].copy()
    rename = {
        "Número da WO": "O.S.",
        "Recurso": "Técnico",
        "_EquipeMonitor": "Monitor",
        "_EquipeBase": "Região",
        "Status da Atividade": "Status",
        "_Baixa": "Situação da baixa",
        "_ResultadoVol": "Resultado",
    }
    if contract_column:
        rename[contract_column] = "Contrato"
    table = table.rename(columns=rename)
    table["Região"] = clean_text(table["Região"]).map(_vol_base_label)
    table = table.sort_values(["Técnico", "O.S."], kind="stable")
    return table.reset_index(drop=True)


def _vol_target_text() -> str:
    """Meta corporativa de taxa de execução em texto (80%)."""
    return f"{format_decimal(VOL_EXECUTION_TARGET * 100, 0)}%"


def _vol_compare_tiles(
    metrics: dict[str, float], exec_value_tone: str
) -> list[dict[str, str]]:
    """Tiles do comparativo Escalados × Montados."""
    return [
        {
            "label": "O.S. / TÉCNICO",
            "value": format_decimal(metrics["orders_per_tech"]),
            "caption": f"{format_integer(metrics['total'])} total",
            "tone": "",
        },
        {
            "label": "EXEC. / TÉCNICO",
            "value": format_decimal(metrics["exec_per_tech"]),
            "caption": f"{format_integer(metrics['executed'])} exec.",
            "tone": exec_value_tone,
        },
        {
            "label": "PROJEÇÃO / TÉC.",
            "value": format_decimal(metrics["projection_per_tech"]),
            "caption": f"{format_integer(metrics['projection'])} proj.",
            "tone": "",
        },
        {
            "label": "NÃO EXEC. / TÉC.",
            "value": format_decimal(metrics["unproductive_per_tech"]),
            "caption": f"quebra {format_percent(metrics['break_rate'])}",
            "tone": "",
        },
        {
            "label": "PENDENTES / TÉC.",
            "value": format_decimal(metrics["pending_per_tech"]),
            "caption": f"{format_integer(metrics['pending'])} pend.",
            "tone": "",
        },
        {
            "label": "TAXA EXECUÇÃO",
            "value": format_percent(metrics["exec_rate"]),
            "caption": f"meta {_vol_target_text()}",
            "tone": "",
        },
    ]


def _vol_panel_foot(exec_per_tech: float, goal: int, bar_color: str) -> dict[str, object]:
    """Rodapé do painel comparativo: status vs meta diária por técnico."""
    ratio = exec_per_tech / goal if goal else 0.0
    fill = min(max(ratio, 0.0), 1.0) * 100
    if goal and exec_per_tech >= goal:
        return {
            "status": "Na meta",
            "icon": "✅",
            "tone": "green",
            "fill": fill,
            "bar": bar_color,
            "gap": f"meta {goal} atingida",
        }
    gap = format_decimal(goal - exec_per_tech) if goal else "0,0"
    return {
        "status": "Abaixo",
        "icon": "⚠️",
        "tone": "amber",
        "fill": fill,
        "bar": bar_color,
        "gap": f"~{gap} vs meta {goal}",
    }


def render_vol_banner(base_label: str, registros: int) -> None:
    """Faixa superior com a base ativa e o volume de registros do dia."""
    st.markdown(
        f"""
        <section class="vol-banner" aria-label="Base ativa da volumetria">
          <div class="vol-banner-label">
            <span aria-hidden="true">📋</span>
            <span>Base ativa:</span>
            <span class="vol-banner-badge">{escape(base_label)}</span>
          </div>
          <div class="vol-banner-meta">{escape(format_integer(registros))} registros</div>
        </section>
        """,
        unsafe_allow_html=True,
    )


def render_vol_section_header(
    icon: str, title: str, badge: str, tone: str, caption: str
) -> None:
    """Cabeçalho de seção com selo e descrição."""
    st.markdown(
        f"""
        <div class="vol-section">
          <div class="vol-section-title">
            <span aria-hidden="true">{icon}</span>
            <span>{escape(title)}</span>
          </div>
          <span class="vol-badge vol-badge-{tone}">{escape(badge)}</span>
        </div>
        <div class="vol-caption">{escape(caption)}</div>
        """,
        unsafe_allow_html=True,
    )


def render_vol_kpi(label: str, value: str, caption: str, tone: str) -> None:
    """Card escuro de indicador com selo superior colorido."""
    st.markdown(
        f"""
        <article class="vol-kpi vol-kpi-{tone}">
          <div class="vol-kpi-label">{escape(label)}</div>
          <div class="vol-kpi-value">{escape(value)}</div>
          <div class="vol-kpi-caption">{escape(caption)}</div>
        </article>
        """,
        unsafe_allow_html=True,
    )


def render_vol_panel(
    tone: str,
    tag: str,
    title: str,
    technicians: int,
    tiles: list[dict[str, str]],
    foot: dict[str, object],
) -> None:
    """Painel do comparativo Escalados × Montados."""
    dot_color = "#22C55E" if tone == "green" else "#FACC15"
    tiles_html = "".join(
        f"""
        <div class="vol-tile">
          <div class="vol-tile-label">{escape(tile['label'])}</div>
          <div class="vol-tile-value{' vol-tile-value-' + tile['tone'] if tile['tone'] else ''}">{escape(tile['value'])}</div>
          <div class="vol-tile-caption">{escape(tile['caption'])}</div>
        </div>
        """
        for tile in tiles
    )
    st.markdown(
        f"""
        <article class="vol-panel">
          <header class="vol-panel-header vol-panel-header-{tone}">
            <div class="vol-panel-identity">
              <div class="vol-panel-dot"><span style="background: {dot_color};"></span></div>
              <div>
                <div class="vol-panel-tag">{escape(tag)}</div>
                <div class="vol-panel-title">{escape(title)}</div>
              </div>
            </div>
            <div class="vol-panel-count">
              <div class="vol-panel-count-value">{escape(str(technicians))}</div>
              <div class="vol-panel-count-label">TÉCNICOS</div>
            </div>
          </header>
          <div class="vol-panel-body">{tiles_html}</div>
          <footer class="vol-panel-foot">
            <span class="vol-foot-status vol-foot-status-{foot['tone']}">
              <span aria-hidden="true">{foot['icon']}</span>{escape(str(foot['status']))}
            </span>
            <div class="vol-foot-track" role="progressbar" aria-valuemin="0" aria-valuemax="100"
                 aria-valuenow="{float(foot['fill']):.1f}">
              <span style="width: {float(foot['fill']):.1f}%; background: {foot['bar']};"></span>
            </div>
            <span class="vol-foot-gap">{escape(str(foot['gap']))}</span>
          </footer>
        </article>
        """,
        unsafe_allow_html=True,
    )


def render_vol_diff(
    difference: int,
    montados: int,
    escalados: int,
    exec_escalados: float,
    exec_montados: float,
) -> None:
    """Barra de diferença entre a escala fixa e a base importada."""
    st.markdown(
        f"""
        <section class="vol-diff" aria-label="Diferença entre técnicos montados e escalados">
          <div class="vol-diff-group">
            <span class="vol-diff-label">DIFERENÇA</span>
            <span class="vol-diff-value">{escape(str(difference))} técnico(s)</span>
            <span class="vol-diff-note">Montados ({escape(str(montados))}) − Escalados ({escape(str(escalados))})</span>
          </div>
          <div class="vol-diff-group">
            <span class="vol-diff-note">Exec/téc: Escalados {format_decimal(exec_escalados)} × Montados {format_decimal(exec_montados)}</span>
          </div>
        </section>
        """,
        unsafe_allow_html=True,
    )


def render_vol_table_banner(icon: str, title: str) -> None:
    """Faixa escura que antecede as tabelas de análise."""
    st.markdown(
        f"""
        <div class="vol-table-banner">
          <span aria-hidden="true">{icon}</span>
          <span>{escape(title)}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_volumetria_page(uploaded_file, resumo_tab=None, detalhe_tab=None) -> None:
    """Exibe o painel de volumetria do dia: indicadores, comparativo e análises."""
    abas_externas = resumo_tab is not None and detalhe_tab is not None
    if not abas_externas:
        st.title("Volumetria", icon=":material/monitoring:")
    if uploaded_file is None:
        st.info("Carregue um arquivo CSV ou XLSX na sidebar para calcular a volumetria.")
        return

    try:
        activities = load_activities(uploaded_file.getvalue(), uploaded_file.name)
    except (
        UnicodeDecodeError,
        pd.errors.ParserError,
        pd.errors.EmptyDataError,
        InvalidFileException,
        BadZipFile,
        ValueError,
    ) as error:
        st.error(f"Não foi possível interpretar o arquivo enviado: {error}")
        return

    missing_columns = [column for column in REQUIRED_COLUMNS if column not in activities]
    if missing_columns:
        st.error(
            "O arquivo não contém todas as colunas necessárias para calcular a "
            "volumetria: " + ", ".join(missing_columns)
        )
        return

    prepared = prepare_activities(activities)
    data = eligible_projection_activities(prepared.data)
    if data.empty:
        st.info("Não há registros válidos para calcular a volumetria.")
        return

    dates = sorted(
        (value for value in data["Data"].unique() if str(value).strip()),
        key=lambda value: (
            pd.to_datetime(value, dayfirst=True, errors="coerce")
            if not pd.isna(pd.to_datetime(value, dayfirst=True, errors="coerce"))
            else pd.Timestamp.min
        ),
    )
    if not dates:
        st.info("O arquivo não contém datas para calcular a volumetria.")
        return
    if len(dates) > 1:
        selected_date = cast(
            str, st.selectbox("Data da volumetria", dates, index=len(dates) - 1)
        )
    else:
        selected_date = dates[-1]
    day = data.loc[data["Data"].eq(selected_date)].copy()

    assets = load_asset_snapshot()
    if assets is None:
        st.warning(
            "A Lista de Ativos não pôde ser lida; equipes e técnicos aparecem "
            "como “Sem cadastro”."
        )
    day = add_team_metadata(day, assets)

    classified_day = volume_status_frame(day)
    day_orders = volume_day_orders(classified_day)
    if day_orders.empty:
        st.info("Nenhuma O.S. válida encontrada na data selecionada.")
        return

    overall = volume_metrics_for(day_orders, len(entity_set(classified_day, "Recurso")))
    escalados = int(overall["technicians"])

    base_label = _vol_base_label(_vol_dominant_value(classified_day, "_EquipeBase"))
    if not abas_externas:
        render_vol_banner(base_label, len(classified_day))

    equipes = volumetry_equipes_table(classified_day, day_orders)
    tecnicos = volumetry_technicians_table(classified_day, day_orders)

    # Padrão Resumo + Detalhe: a aba Resumo concentra os indicadores e o
    # comparativo; a aba Detalhe empilha os quatro detalhamentos sem seletor.
    if not abas_externas:
        resumo_tab, detalhe_tab = st.tabs(
            [
                ":material/analytics: Resumo",
                ":material/groups: Detalhe",
            ]
        )
    with resumo_tab:
        if abas_externas:
            render_vol_banner(base_label, len(classified_day))
        render_vol_section_header(
            "📈",
            "Indicadores Gerais",
            "CONSOLIDADO",
            "blue",
            "Visão consolidada da produção do dia com projeção final estimada.",
        )
        first_row = [
            (
                "Total alocado",
                format_integer(overall["total"]),
                f"{format_integer(overall['pending'])} pendentes",
                "navy",
            ),
            (
                "Executadas",
                format_integer(overall["executed"]),
                f"Taxa: {format_percent(overall['exec_rate'])}",
                "green",
            ),
            (
                "Projeção final",
                format_integer(overall["projection"]),
                "Baseado na taxa atual",
                "slate",
            ),
            ("Meta", _vol_target_text(), "Referência corporativa", "orange"),
        ]
        for column, (label, value, caption, tone) in zip(st.columns(4), first_row):
            with column:
                render_vol_kpi(label, value, caption, tone)
        pending_share = (
            overall["pending"] / overall["total"] if overall["total"] else 0.0
        )
        second_row = [
            (
                "Não executadas",
                format_integer(overall["unproductive"]),
                f"Quebra: {format_percent(overall['break_rate'])}",
                "red",
            ),
            ("Baixadas", format_integer(overall["decided"]), "Exec + Não Exec", "blue"),
            (
                "Pendentes",
                format_integer(overall["pending"]),
                f"{format_percent(pending_share)} do total",
                "slate",
            ),
        ]
        for column, (label, value, caption, tone) in zip(st.columns(3), second_row):
            with column:
                render_vol_kpi(label, value, caption, tone)

        header_columns = st.columns([0.8, 0.2])
        with header_columns[0]:
            render_vol_section_header(
                "👥",
                "Escalados × Montados",
                "COMPARATIVO",
                "amber",
                "Comparativo de força de trabalho e produtividade média entre técnicos "
                "da base importada e escala fixa.",
            )
        with header_columns[1]:
            montados = int(
                st.number_input(
                    "Técnicos montados (valor fixo)",
                    min_value=0,
                    step=1,
                    value=escalados,
                    key="vol_montados",
                    help="Escala fixa usada no Painel 2 do comparativo.",
                )
            )
        montados_metrics = volume_metrics_for(day_orders, montados)
        goal = PROJECTED_ORDERS_PER_TECHNICIAN
        panel_columns = st.columns(2)
        with panel_columns[0]:
            render_vol_panel(
                "green",
                "PAINEL 1 · IMPORTAÇÃO",
                "Técnicos Escalados",
                escalados,
                _vol_compare_tiles(overall, "green"),
                _vol_panel_foot(overall["exec_per_tech"], goal, "#F59E0B"),
            )
        with panel_columns[1]:
            render_vol_panel(
                "orange",
                "PAINEL 2 · VALOR FIXO",
                "Técnicos Montados",
                montados,
                _vol_compare_tiles(montados_metrics, "orange"),
                _vol_panel_foot(montados_metrics["exec_per_tech"], goal, "#DC2626"),
            )
        render_vol_diff(
            montados - escalados,
            montados,
            escalados,
            overall["exec_per_tech"],
            montados_metrics["exec_per_tech"],
        )

    with detalhe_tab:
        st.caption(
            "Explore os dados agrupados por equipe, técnico, monitor individual ou "
            "consulte a base filtrada."
        )
        render_vol_table_banner("👥", f"VOLUMETRIA POR EQUIPE — {selected_date}")
        render_professional_dataframe(
            equipes,
            alt="Volumetria por equipe com total geral",
            custom_style=_vol_table_style,
            total_row_column="Monitor",
            total_row_label="TOTAL GERAL",
        )
        st.download_button(
            "Baixar Equipes",
            data=equipes.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"volumetria_equipes_{selected_date.replace('/', '-')}.csv",
            mime="text/csv",
            icon=":material/download:",
        )
        st.divider()
        render_vol_table_banner("🔧", f"VOLUMETRIA POR TÉCNICO — {selected_date}")
        render_professional_dataframe(
            tecnicos,
            alt="Volumetria por técnico com monitor e meta",
            custom_style=_vol_table_style,
            total_row_column="Técnico",
            total_row_label="TOTAL GERAL",
        )
        st.download_button(
            "Baixar Técnicos",
            data=tecnicos.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"volumetria_tecnicos_{selected_date.replace('/', '-')}.csv",
            mime="text/csv",
            icon=":material/download:",
        )
        st.divider()
        monitor_options = [
            str(value) for value in equipes["Monitor"] if value != "TOTAL GERAL"
        ]
        if not monitor_options:
            st.info("Nenhum monitor com O.S. na data selecionada.")
        else:
            selected_monitor = cast(
                str,
                st.selectbox("Monitor", monitor_options, index=0),
            )
            monitor_orders = day_orders.loc[
                day_orders["_EquipeMonitor"].eq(selected_monitor)
            ]
            monitor_technicians = len(
                entity_set(
                    classified_day.loc[
                        classified_day["_EquipeMonitor"].eq(selected_monitor)
                    ],
                    "Recurso",
                )
            )
            monitor_metrics = volume_metrics_for(monitor_orders, monitor_technicians)
            render_vol_table_banner(
                "🔍", f"DETALHE POR MONITOR — {selected_monitor} — {selected_date}"
            )
            monitor_first_row = [
                (
                    "Total alocado",
                    format_integer(monitor_metrics["total"]),
                    f"{format_integer(monitor_metrics['pending'])} pendentes",
                    "navy",
                ),
                (
                    "Executadas",
                    format_integer(monitor_metrics["executed"]),
                    f"Taxa: {format_percent(monitor_metrics['exec_rate'])}",
                    "green",
                ),
                (
                    "Não executadas",
                    format_integer(monitor_metrics["unproductive"]),
                    f"Quebra: {format_percent(monitor_metrics['break_rate'])}",
                    "red",
                ),
                (
                    "Projeção final",
                    format_integer(monitor_metrics["projection"]),
                    "Baseado na taxa atual",
                    "slate",
                ),
            ]
            for column, (label, value, caption, tone) in zip(
                st.columns(4), monitor_first_row
            ):
                with column:
                    render_vol_kpi(label, value, caption, tone)
            monitor_second_row = [
                (
                    "Taxa de execução",
                    format_percent(monitor_metrics["exec_rate"]),
                    f"Meta {_vol_target_text()}",
                    "blue",
                ),
                (
                    "Técnicos",
                    format_integer(monitor_metrics["technicians"]),
                    "Na base importada",
                    "green",
                ),
                (
                    "OS/Técnico",
                    format_decimal(monitor_metrics["orders_per_tech"]),
                    f"Meta {goal}",
                    "navy",
                ),
                (
                    "Exec/Técnico",
                    format_decimal(monitor_metrics["exec_per_tech"]),
                    f"{format_integer(monitor_metrics['executed'])} executadas",
                    "orange",
                ),
            ]
            for column, (label, value, caption, tone) in zip(
                st.columns(4), monitor_second_row
            ):
                with column:
                    render_vol_kpi(label, value, caption, tone)
            if prepared.contract_column:
                monitor_contracts = len(
                    entity_set(monitor_orders, prepared.contract_column)
                )
                st.caption(
                    f"Contratos distintos no monitor: {format_integer(monitor_contracts)}."
                )
            monitor_technicians_table = tecnicos.loc[
                tecnicos["Monitor"].eq(selected_monitor)
            ].reset_index(drop=True)
            render_professional_dataframe(
                monitor_technicians_table,
                alt=f"Volumetria dos técnicos do monitor {selected_monitor}",
                custom_style=_vol_table_style,
            )
            st.download_button(
                "Baixar técnicos do monitor",
                data=monitor_technicians_table.to_csv(index=False).encode("utf-8-sig"),
                file_name=(
                    f"volumetria_monitor_{selected_monitor.replace('/', '-')}.csv"
                ),
                mime="text/csv",
                icon=":material/download:",
            )
        st.divider()
        render_vol_table_banner("🗂️", f"BASE CONSOLIDADA — {selected_date}")
        base_summary = (
            f"Arquivo: {uploaded_file.name} · {format_integer(len(classified_day))} "
            f"registros · {format_integer(overall['total'])} O.S. distintas"
        )
        if prepared.contract_column:
            contracts_count = len(entity_set(day_orders, prepared.contract_column))
            base_summary += (
                f" · {format_integer(contracts_count)} contratos distintos"
            )
        st.caption(base_summary)
        base_table = volumetry_base_table(classified_day, prepared.contract_column)
        render_professional_dataframe(
            base_table,
            height=560,
            alt="Base consolidada do dia com técnico, monitor, status e resultado",
        )
        st.download_button(
            "Baixar Base Consolidada",
            data=base_table.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"base_consolidada_{selected_date.replace('/', '-')}.csv",
            mime="text/csv",
            icon=":material/download:",
        )
        if not prepared.contract_column:
            st.warning(
                "O upload não contém uma coluna de contrato; a coluna Contrato "
                "não aparece na base consolidada."
            )


def render_producao_page(
    uploaded_file,
    activities: pd.DataFrame,
    contract_column: str | None,
    baixa_column: str | None,
) -> None:
    """Produção do dia: projeção da rota + volumetria nas abas Resumo/Detalhe."""
    resumo_tab, detalhe_tab = st.tabs(
        [
            ":material/analytics: Resumo",
            ":material/groups: Detalhe",
        ]
    )
    render_projection_page(
        activities,
        contract_column,
        baixa_column,
        uploaded_file.name,
        resumo_tab=resumo_tab,
        detalhe_tab=detalhe_tab,
    )
    with resumo_tab:
        st.divider()
    with detalhe_tab:
        st.divider()
    render_volumetria_page(
        uploaded_file, resumo_tab=resumo_tab, detalhe_tab=detalhe_tab
    )


def count_orders(
    frame: pd.DataFrame,
    mask: pd.Series | None = None,
    identity_column: str | None = None,
) -> int:
    """Conta O.S. (ou outra identidade) distintas, ignorando valores vazios."""
    selected = frame if mask is None else frame.loc[mask]
    if selected.empty:
        return 0
    if identity_column:
        return len(entity_set(selected, identity_column))

    order_ids = clean_text(selected["Número da WO"])
    return int(order_ids[is_present(order_ids)].nunique())


def entity_set(frame: pd.DataFrame, column: str) -> set[str]:
    """Valores distintos preenchidos de uma coluna (sem sentinelas vazias)."""
    values = clean_text(frame[column])
    return set(values[is_present(values)].tolist())


def count_orders_without_value(frame: pd.DataFrame, column: str) -> int:
    """Conta O.S. sem valor válido em uma dimensão, sem repetir números da WO."""
    work_orders = clean_text(frame["Número da WO"])
    valid_order = is_present(work_orders)
    if not valid_order.any():
        return 0
    values = clean_text(frame[column])
    has_value = is_present(values)
    assignments = pd.DataFrame(
        {"WO": work_orders[valid_order], "HasValue": has_value[valid_order]}
    )
    return int((~assignments.groupby("WO", sort=False)["HasValue"].any()).sum())


def break_rate(frame: pd.DataFrame, contract_column: str | None) -> tuple[float, int, int]:
    executed_orders = count_orders(frame, frame["_Executada"])
    unproductive_orders = count_orders(frame, frame["_Improdutiva"])
    denominator = executed_orders + unproductive_orders

    if contract_column:
        executed = entity_set(frame.loc[frame["_Executada"]], contract_column)
        unproductive = entity_set(frame.loc[frame["_Improdutiva"]], contract_column)
        unproductive -= executed
        executed_count = len(executed)
        unproductive_count = len(unproductive)
    else:
        executed_count = executed_orders
        unproductive_count = unproductive_orders

    return (
        unproductive_orders / denominator if denominator else 0.0,
        executed_count,
        unproductive_count,
    )


def prepare_dashboard_orders(
    activities: pd.DataFrame, *, by_date: bool = False
) -> pd.DataFrame:
    """Classifica O.S.; `by_date` conta a mesma O.S. em dias de rota distintos."""
    data = activities.copy()
    work_orders = clean_text(data["Número da WO"])
    valid_wo = is_present(work_orders)
    data = data.loc[valid_wo].copy()
    if data.empty:
        data["_DashboardWO"] = pd.Series(dtype="string")
        data["_ResultadoOSError"] = pd.Series(dtype="string")
        data["_PrioridadeResultado"] = pd.Series(dtype="int64")
        data["_MotivoQuebra"] = pd.Series(dtype="string")
        return data

    data["_DashboardWO"] = work_orders.loc[data.index]

    baixa_status = (
        clean_text(data["_StatusBaixa"]).map(normalize_header)
        if "_StatusBaixa" in data.columns
        else pd.Series("", index=data.index, dtype="string")
    )
    status = (
        clean_text(data["Status da Atividade"]).map(normalize_header)
        if "Status da Atividade" in data.columns
        else pd.Series("", index=data.index, dtype="string")
    )
    os_type_column = find_column(list(data.columns), "Tipo de OS")
    os_type = (
        clean_text(data[os_type_column]).map(normalize_header)
        if os_type_column
        else pd.Series("", index=data.index, dtype="string")
    )
    unproductive = (
        baixa_status.eq("nao executada")
        | os_type.str.contains("improdutiv", regex=False)
        | status.str.contains("improdutiv", regex=False)
    )
    executed = (
        baixa_status.eq("executada")
        | os_type.str.contains("produtiv", regex=False)
        | status.str.contains("conclu|execut", regex=True)
    ) & ~unproductive
    data["_ResultadoOSError"] = "Pendente"
    data.loc[unproductive, "_ResultadoOSError"] = "Improdutiva"
    data.loc[executed, "_ResultadoOSError"] = "Executada"

    # Uma O.S. é uma unidade. Quando há linhas repetidas, a concluída prevalece;
    # caso contrário, conserva-se a primeira linha que permite detalhar a quebra.
    data["_PrioridadeResultado"] = (
        data["_ResultadoOSError"]
        .map({"Pendente": 0, "Improdutiva": 1, "Executada": 2})
        .fillna(0)
        .astype(int)
    )
    data = data.sort_values("_PrioridadeResultado", ascending=False, kind="stable")
    identity_columns = ["_DashboardWO"]
    if by_date and "Data" in data.columns:
        identity_columns.insert(0, "Data")
    data = data.drop_duplicates(identity_columns, keep="first").copy()

    reason_column = find_column(list(data.columns), "baixa")
    if "_Baixa" in data.columns:
        reason = clean_text(data["_Baixa"])
    elif reason_column:
        reason = clean_text(data[reason_column])
    else:
        reason = pd.Series("", index=data.index, dtype="string")
    data["_MotivoQuebra"] = reason.where(
        is_present(reason),
        "Sem código / motivo informado",
    )
    return data


def break_summary(orders: pd.DataFrame, dimension: str) -> pd.DataFrame:
    """Volume e taxa de quebra por motivo, técnico ou cidade."""
    columns = [
        dimension,
        "O.S. improdutivas",
        "O.S. executadas",
        "O.S. avaliadas",
        "Taxa de quebra",
    ]
    if orders.empty or "_ResultadoOSError" not in orders.columns:
        return pd.DataFrame(columns=columns)
    eligible = orders.loc[
        orders["_ResultadoOSError"].isin(["Executada", "Improdutiva"])
    ].copy()
    if eligible.empty:
        return pd.DataFrame(columns=columns)

    labels = (
        clean_text(eligible[dimension])
        if dimension in eligible.columns
        else pd.Series("Não informado", index=eligible.index, dtype="string")
    )
    eligible[dimension] = labels.where(is_present(labels), "Não informado")
    counts = (
        eligible.groupby([dimension, "_ResultadoOSError"], sort=False)["_DashboardWO"]
        .nunique()
        .unstack(fill_value=0)
    )
    summary = pd.DataFrame(index=counts.index)
    improdutivas = counts["Improdutiva"] if "Improdutiva" in counts.columns else 0
    executadas = counts["Executada"] if "Executada" in counts.columns else 0
    summary["O.S. improdutivas"] = improdutivas
    summary["O.S. executadas"] = executadas
    summary["O.S. avaliadas"] = (
        summary["O.S. improdutivas"] + summary["O.S. executadas"]
    )
    for column in ("O.S. improdutivas", "O.S. executadas", "O.S. avaliadas"):
        summary[column] = pd.to_numeric(summary[column], errors="coerce").fillna(0).astype(int)
    summary["Taxa de quebra"] = summary["O.S. improdutivas"].div(
        summary["O.S. avaliadas"].where(summary["O.S. avaliadas"].ne(0))
    ).fillna(0.0)
    return (
        summary.reset_index()
        .sort_values(
            ["O.S. improdutivas", "Taxa de quebra", dimension],
            ascending=[False, False, True],
            kind="stable",
        )
        .reset_index(drop=True)[columns]
    )


def demand_heatmap(activities: pd.DataFrame) -> tuple[pd.DataFrame, int, int]:
    """Matriz O.S. únicas por data e faixa de início; retorna ausências de horário."""
    data = activities.copy()
    minutes = parse_time_to_minutes(data["Início"])
    data["_MinutosInicio"] = minutes
    period_labels = [period[0] for period in HEATMAP_PERIODS]
    data["_FaixaHoraria"] = pd.NA
    for label, start, end in HEATMAP_PERIODS:
        data.loc[minutes.ge(start) & minutes.lt(end), "_FaixaHoraria"] = label

    dates = clean_text(data["Data"])
    valid_date = is_present(dates)
    valid_time = data["_FaixaHoraria"].notna()
    work_orders = clean_text(data["Número da WO"])
    valid_wo = is_present(work_orders)

    usable = data.loc[valid_date & valid_time & valid_wo].copy()
    usable["Data"] = dates.loc[usable.index]
    usable["Número da WO"] = work_orders.loc[usable.index]
    usable = usable.sort_values("_MinutosInicio", kind="stable").drop_duplicates(
        ["Data", "Número da WO"]
    )
    if usable.empty:
        matrix = pd.DataFrame(columns=period_labels)
        return matrix, int((~valid_time).sum()), int((valid_time & ~valid_date).sum())

    ordered_dates = sorted(
        usable["Data"].unique(),
        key=lambda value: pd.to_datetime(value, dayfirst=True, errors="coerce"),
    )
    matrix = (
        usable.groupby(["Data", "_FaixaHoraria"])["Número da WO"]
        .nunique()
        .unstack(fill_value=0)
        .reindex(index=ordered_dates, columns=period_labels, fill_value=0)
    )
    missing_time = int((~valid_time).sum())
    missing_date = int((valid_time & ~valid_date).sum())
    return matrix, missing_time, missing_date


def workload_summary(activities: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Carga diária por técnico; limites relativos sinalizam picos e baixa carga."""
    orders = prepare_dashboard_orders(activities, by_date=True)
    eligible = orders.copy()
    for column in ("Recurso", "Data"):
        if column in eligible.columns:
            eligible[column] = clean_text(eligible[column])
        else:
            eligible[column] = pd.Series("", index=eligible.index, dtype="string")
    eligible = eligible.loc[
        is_present(eligible["Recurso"]) & is_present(eligible["Data"])
    ].copy()
    if eligible.empty:
        return pd.DataFrame(), pd.DataFrame()

    daily = (
        eligible.groupby(["Data", "Recurso"], as_index=False)
        .agg(
            **{
                "O.S. atribuídas": ("_DashboardWO", "nunique"),
                "O.S. executadas": (
                    "_ResultadoOSError",
                    lambda values: int(values.eq("Executada").sum()),
                ),
            }
        )
    )
    daily_average = daily.groupby("Data")["O.S. atribuídas"].transform("mean")
    daily["Índice de carga"] = daily["O.S. atribuídas"].div(daily_average.where(daily_average.ne(0)))
    daily["Faixa de carga"] = "Equilibrada"
    daily.loc[daily["Índice de carga"].lt(0.7), "Faixa de carga"] = "Baixa (<70% da média)"
    daily.loc[daily["Índice de carga"].gt(1.3), "Faixa de carga"] = "Alta (>130% da média)"

    summary = (
        daily.groupby("Recurso")
        .agg(
            **{
                "O.S. totais": ("O.S. atribuídas", "sum"),
                "O.S./dia ativo": ("O.S. atribuídas", "mean"),
                "Executadas/dia": ("O.S. executadas", "mean"),
                "Índice de carga": ("Índice de carga", "mean"),
                "Dias analisados": ("Data", "nunique"),
                "Dias de carga alta": ("Faixa de carga", lambda values: int(values.str.startswith("Alta").sum())),
                "Dias de carga baixa": ("Faixa de carga", lambda values: int(values.str.startswith("Baixa").sum())),
            }
        )
        .reset_index()
    )
    summary["Carga relativa"] = "Equilibrada"
    summary.loc[summary["Índice de carga"].lt(0.7), "Carga relativa"] = "Baixa"
    summary.loc[summary["Índice de carga"].gt(1.3), "Carga relativa"] = "Alta"
    return summary.sort_values("O.S./dia ativo", ascending=False).reset_index(drop=True), daily


def management_group_table(
    orders: pd.DataFrame,
    dimensions: list[tuple[str, str]],
    *,
    count_technicians: bool = False,
    count_cities: bool = False,
) -> pd.DataFrame:
    """Gera O.S. e taxas por data e pelas dimensões escolhidas."""
    display_columns = [label for label, _ in dimensions]
    metric_columns = [
        "O.S. total",
        "O.S. executadas",
        "O.S. improdutivas",
        "O.S. pendentes",
        "Taxa de conclusão",
        "Taxa de quebra",
    ]
    if count_technicians:
        metric_columns.append("Técnicos")
    if count_cities:
        metric_columns.append("Cidades")
    if orders.empty:
        return pd.DataFrame(columns=[*display_columns, *metric_columns])

    group_columns = [column for _, column in dimensions]
    grouped_orders = orders.copy()
    for label, column in dimensions:
        if column not in grouped_orders.columns:
            grouped_orders[column] = "Não informado"
        values = clean_text(grouped_orders[column])
        missing_label = "Sem data" if label == "Data" else "Não informado"
        grouped_orders[column] = values.where(is_present(values), missing_label)

    rows: list[dict[str, Any]] = []
    grouping: str | list[str] = (
        group_columns[0] if len(group_columns) == 1 else group_columns
    )
    for group_key, group in grouped_orders.groupby(grouping, dropna=False, sort=False):
        keys = group_key if isinstance(group_key, tuple) else (group_key,)
        record: dict[str, Any] = {
            label: str(value).strip() for (label, _), value in zip(dimensions, keys)
        }
        total = count_orders(group)
        executed = count_orders(group, group["_ResultadoOSError"].eq("Executada"))
        unproductive = count_orders(group, group["_ResultadoOSError"].eq("Improdutiva"))
        pending = count_orders(group, group["_ResultadoOSError"].eq("Pendente"))
        evaluated = executed + unproductive
        record.update(
            {
                "O.S. total": total,
                "O.S. executadas": executed,
                "O.S. improdutivas": unproductive,
                "O.S. pendentes": pending,
                "Taxa de conclusão": executed / total if total else 0.0,
                "Taxa de quebra": unproductive / evaluated if evaluated else 0.0,
            }
        )
        if count_technicians:
            technician_ids = clean_text(group["_EquipeIdentificador"])
            record["Técnicos"] = int(
                technician_ids[is_present(technician_ids)].nunique()
            )
        if count_cities:
            city_values = clean_text(group["Cidade"])
            record["Cidades"] = int(city_values[is_present(city_values)].nunique())
        rows.append(record)

    summary = pd.DataFrame(rows, columns=[*display_columns, *metric_columns])
    if "Data" in summary.columns:
        summary["_DataOrdenacao"] = pd.to_datetime(
            summary["Data"], dayfirst=True, errors="coerce"
        )
        sort_columns = [
            "_DataOrdenacao",
            *[column for column in display_columns if column != "Data"],
        ]
        summary = summary.sort_values(
            sort_columns, kind="stable", na_position="last"
        ).drop(columns="_DataOrdenacao")
    return summary.reset_index(drop=True)


def management_report_tables(
    activities: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Resumo diário, por equipe e por cidade para o período carregado."""
    orders = prepare_dashboard_orders(activities, by_date=True)
    if orders.empty:
        empty = pd.DataFrame()
        return empty, empty, empty

    fallback_values = {
        "_EquipeMonitor": "Sem cadastro",
        "_EquipeBase": "Sem cadastro",
        "_EquipeSituacao": "Sem cadastro",
        "_EquipeLogin": "Não informado",
        "_EquipeTecnico": "Sem cadastro",
        "_EquipeIdentificador": "Não informado",
    }
    for column, value in fallback_values.items():
        if column not in orders.columns:
            orders[column] = value
        else:
            cleaned = clean_text(orders[column])
            orders[column] = cleaned.where(is_present(cleaned), value)
    date_values = (
        clean_text(orders["Data"])
        if "Data" in orders.columns
        else pd.Series("Sem data", index=orders.index, dtype="string")
    )
    orders["Data"] = date_values.where(is_present(date_values), "Sem data")

    daily = management_group_table(
        orders,
        [("Data", "Data")],
        count_technicians=True,
        count_cities=True,
    )
    team = management_group_table(
        orders,
        [
            ("Data", "Data"),
            ("Monitor", "_EquipeMonitor"),
            ("Base", "_EquipeBase"),
            ("Situação do técnico", "_EquipeSituacao"),
            ("Login do técnico", "_EquipeLogin"),
            ("Técnico", "_EquipeTecnico"),
        ],
    )
    cities = management_group_table(
        orders,
        [("Data", "Data"), ("Cidade", "Cidade")],
        count_technicians=True,
    )
    return daily, team, cities


def management_workbook(
    daily: pd.DataFrame,
    team: pd.DataFrame,
    cities: pd.DataFrame,
    source_name: str,
    selected_filters: dict[str, list[str]],
) -> bytes:
    """Monta um XLSX formatado com abas diária, equipe, cidade e filtros."""
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    filter_names = {
        **{column: label for label, column in TEAM_FILTERS.items()},
        "Status da Atividade": "Status da O.S.",
        "Tipo de Atividade.1": "Tipo de atividade",
        "Cidade": "Cidade",
        "_Baixa": "Código de baixa",
        "_StatusBaixa": "Situação da baixa",
        "_Busca": "Busca livre",
    }
    applied_filters = [
        {"Filtro": filter_names.get(column, column), "Seleção": ", ".join(values)}
        for column, values in selected_filters.items()
        if values
    ]
    if not applied_filters:
        applied_filters = [{"Filtro": "Filtros", "Seleção": "Todos os registros"}]
    dates = daily["Data"].astype(str).tolist() if "Data" in daily else []
    period = f"{dates[0]} a {dates[-1]}" if dates else "Sem data"
    metadata = pd.DataFrame(
        [
            {"Item": "Relatório", "Valor": "Acompanhamento da rota diária"},
            {"Item": "Arquivo", "Valor": source_name},
            {"Item": "Período", "Valor": period},
            {"Item": "Gerado em", "Valor": datetime.now().strftime("%d/%m/%Y %H:%M")},
            *[{"Item": row["Filtro"], "Valor": row["Seleção"]} for row in applied_filters],
        ]
    )

    output = BytesIO()
    sheets = {
        "Por período": daily,
        "Por equipe": team,
        "Por cidade": cities,
        "Filtros": metadata,
    }
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        for sheet_name, frame in sheets.items():
            frame.to_excel(writer, sheet_name=sheet_name, index=False)
        workbook = writer.book
        header_fill = PatternFill("solid", fgColor="012869")
        header_font = Font(color="FFFFFF", bold=True)
        accent = Side(style="medium", color="F37C04")
        for worksheet in workbook.worksheets:
            worksheet.freeze_panes = "A2"
            worksheet.sheet_view.showGridLines = False
            worksheet.auto_filter.ref = worksheet.dimensions
            for cell in worksheet[1]:
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(vertical="center", wrap_text=True)
                cell.border = Border(bottom=accent)
            worksheet.row_dimensions[1].height = 30
            for column_index, cells in enumerate(worksheet.columns, start=1):
                values = [len(str(cell.value or "")) for cell in cells]
                width = min(38, max(12, max(values, default=10) + 2))
                worksheet.column_dimensions[get_column_letter(column_index)].width = width
                header = str(worksheet.cell(1, column_index).value or "")
                for cell in list(cells)[1:]:
                    if "Taxa de" in header:
                        cell.number_format = "0.0%"
                    elif header.startswith("O.S.") or header in {"Técnicos", "Cidades"}:
                        cell.number_format = "#,##0"
    return output.getvalue()


def render_management_summary(
    activities: pd.DataFrame,
    source_name: str,
    selected_filters: dict[str, list[str]],
) -> None:
    """Painel executivo de rota diária com exportação multi-aba em XLSX."""
    daily, team, cities = management_report_tables(activities)
    if daily.empty:
        st.info("Não há O.S. com data e identificador para compor o resumo gerencial.")
        return

    evaluated = int(daily["O.S. executadas"].sum() + daily["O.S. improdutivas"].sum())
    unproductive = int(daily["O.S. improdutivas"].sum())
    total_orders = int(daily["O.S. total"].sum())
    break_percent = unproductive / evaluated if evaluated else 0.0
    dates = daily["Data"].astype(str).tolist()
    metric_columns = st.columns(4)
    metric_columns[0].metric("Período", f"{dates[0]} a {dates[-1]}")
    metric_columns[1].metric("Dias de rota", format_integer(len(daily)))
    metric_columns[2].metric("O.S. no período", format_integer(total_orders))
    metric_columns[3].metric("Quebra acumulada", format_percent(break_percent))
    st.caption(
        "Cada data representa uma rota diária do arquivo carregado. "
        "A planilha exportada inclui abas por período, equipe e cidade."
    )

    report_views = {
        "Por período": daily,
        "Por equipe": team,
        "Por cidade": cities,
    }
    selected_view = st.selectbox(
        "Visualizar resumo",
        list(report_views),
        key="management_report_view",
    )
    table = report_views[selected_view]
    report_columns: dict[str, Any] = {}
    for column in table.columns:
        if column == "Data":
            report_columns[column] = st.column_config.TextColumn(column, width="medium", pinned=True)
        elif column == "Taxa de conclusão":
            report_columns[column] = st.column_config.ProgressColumn(
                column, format="percent", min_value=0, max_value=1, color=TOTALE_BLUE
            )
        elif column == "Taxa de quebra":
            report_columns[column] = st.column_config.ProgressColumn(
                column, format="percent", min_value=0, max_value=1, color=TOTALE_ORANGE
            )
        elif column.startswith("O.S.") or column in {"Técnicos", "Cidades"}:
            report_columns[column] = st.column_config.NumberColumn(
                column, format="localized", width="medium"
            )
        else:
            report_columns[column] = st.column_config.TextColumn(column, width="medium")
    render_professional_dataframe(
        table,
        column_config=report_columns,
        alt=f"Resumo gerencial de acompanhamento diário {selected_view.lower()}",
    )

    report = management_workbook(daily, team, cities, source_name, selected_filters)
    st.download_button(
        "Baixar relatório gerencial Excel",
        data=report,
        file_name="relatorio_gerencial_rota_diaria.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        icon=":material/download:",
    )


def technician_monitor_lookup() -> dict[str, str]:
    assets = load_assets(ASSETS_FILE.read_bytes())
    lookup: dict[str, str] = {}
    for _, row in assets.iterrows():
        monitor = str(row.get("Monitor", "")).strip()
        if not monitor:
            continue
        for column in ("RE", "Login", "Técnico"):
            key = normalize_header(str(row.get(column, "")).strip())
            if key:
                lookup[key] = monitor
    return lookup


def build_projection_share_image(
    *,
    selected_date: str,
    source_name: str,
    technicians: int,
    areas: int,
    total_orders: int,
    completion: float,
    projection: int,
    executed: int,
    adhesion: int,
    unproductive: int,
    pending: int,
    break_rate_value: float,
    target_break_percent: int,
    route_entity_label: str,
    executed_contracts: int,
    unproductive_contracts: int,
    category_rows: list[dict[str, object]],
    monitor_rows: list[dict[str, object]],
) -> bytes:
    """Monta uma imagem PNG completa e legível para compartilhar pelo WhatsApp."""
    table_count = max(len(monitor_rows), 1)
    table_row_step = min(0.038, 0.20 / table_count)
    monitor_panel_bottom = max(0.235, 0.45 - table_row_step * (table_count - 1) - 0.035)
    footer_y = max(0.075, monitor_panel_bottom - 0.12)
    crop_bottom = max(0.04, footer_y - 0.03)
    figure = Figure(figsize=(14, 16 * (1 - crop_bottom)), dpi=180, facecolor="#F3F7FB")
    canvas = FigureCanvasAgg(figure)
    axis = figure.add_axes([0, 0, 1, 1])
    axis.set_xlim(0, 1)
    axis.set_ylim(crop_bottom, 1)
    axis.axis("off")

    def text(
        x: float,
        y: float,
        value: str,
        size: float,
        color: str = "#172033",
        family: str = "roboto",
        **kwargs,
    ) -> None:
        font_family = REPORT_MONTSERRAT_FAMILY if family == "montserrat" else REPORT_ROBOTO_FAMILY
        weight = kwargs.pop("weight", "normal")
        axis.text(
            x, y, value, fontsize=size, color=color,
            fontproperties=FontProperties(family=font_family, size=size, weight=weight),
            **kwargs,
        )

    def panel(
        x: float,
        y: float,
        width: float,
        height: float,
        face: str = "#FFFFFF",
        edge: str = "#D7E0EA",
    ) -> None:
        axis.add_patch(
            FancyBboxPatch(
                (x, y), width, height,
                boxstyle="round,pad=0.008,rounding_size=0.012",
                linewidth=0.8, edgecolor=edge, facecolor=face,
            )
        )

    axis.add_patch(FancyBboxPatch((0.025, 0.91), 0.95, 0.07, boxstyle="round,pad=0.01,rounding_size=0.02",
                                  linewidth=0, facecolor="#012869"))
    axis.add_patch(FancyBboxPatch((0.025, 0.91), 0.012, 0.07, boxstyle="round,pad=0.004,rounding_size=0.01",
                                  linewidth=0, facecolor="#E87524"))
    text(0.055, 0.948, "ACOMPANHAMENTO E PROJEÇÃO", 23, "#FFFFFF", family="montserrat", weight="bold", va="center")
    text(0.055, 0.922, f"{selected_date}  ·  {source_name}", 12, "#D9E6FF", va="center")
    axis.add_patch(FancyBboxPatch((0.82, 0.936), 0.13, 0.026, boxstyle="round,pad=0.004,rounding_size=0.009",
                                  linewidth=0, facecolor="#0A48AA"))
    text(0.835, 0.949, "TOTALE  •  ABCDM", 8.5, "#FFFFFF", family="montserrat", weight="bold", va="center")

    metric_cards = [
        ("TÉCNICOS", f"{technicians}", "na rota"),
        ("ROTA CONCLUÍDA", f"{completion:.1%}".replace(".", ","), f"{executed} de {total_orders} O.S."),
        ("PROJEÇÃO", f"{projection}", "O.S. executadas"),
        ("ÁREAS", f"{areas}", "atendidas no dia"),
        ("ADESÕES (ND)", f"{adhesion}", "executadas"),
        ("IMPRODUTIVAS", f"{unproductive}", f"quebra {break_rate_value:.1%}".replace(".", ",")),
        ("PENDENTES", f"{pending}", "O.S. em aberto"),
        ("META DE QUEBRA", f"≤ {target_break_percent}%", "referência"),
    ]
    metric_palette = [
        ("#0A48AA", "#EEF4FF"), ("#07805D", "#ECFDF5"),
        ("#E87524", "#FFF5EB"), ("#2563EB", "#EFF6FF"),
        ("#0F766E", "#E6FFFB"), ("#D04F32", "#FFF1EC"),
        ("#58677D", "#F1F5F9"), ("#6D4CC3", "#F5F3FF"),
    ]
    card_width, card_height = 0.225, 0.063
    for index, (label, value, caption) in enumerate(metric_cards):
        row, column = divmod(index, 4)
        x = 0.025 + column * 0.24
        y = 0.815 - row * 0.075
        accent, tint = metric_palette[index]
        panel(x, y, card_width, card_height, face=tint, edge=accent)
        axis.add_patch(FancyBboxPatch((x + 0.006, y + 0.008), 0.006, card_height - 0.016,
                                      boxstyle="round,pad=0.001,rounding_size=0.003",
                                      linewidth=0, facecolor=accent))
        text(x + 0.02, y + 0.046, label, 10, "#536277", family="montserrat", weight="bold")
        text(x + 0.02, y + 0.025, value, 21, accent, family="montserrat", weight="bold")
        text(x + 0.02, y + 0.009, caption, 9, "#64748B")

    panel(0.025, 0.54, 0.95, 0.165)
    text(0.05, 0.68, "QUEBRA POR TIPO DE SERVIÇO", 15, "#012869", family="montserrat", weight="bold")
    legend_items = [("#0A48AA", "Executadas"), ("#F37C04", "Improdutivas"), ("#CBD5E1", "Pendentes")]
    legend_x = 0.58
    for color, label in legend_items:
        axis.add_patch(FancyBboxPatch((legend_x, 0.674), 0.012, 0.009, boxstyle="round,pad=0.001,rounding_size=0.002",
                                      linewidth=0, facecolor=color))
        text(legend_x + 0.017, 0.679, label, 8, "#64748B", va="center")
        legend_x += 0.12
    max_category_total = max((int(category["total"]) for category in category_rows), default=1) or 1
    category_y = 0.65
    for category in category_rows:
        title = str(category["title"])
        rate = float(category["rate"])
        done = int(category["executed"])
        broken = int(category["unproductive"])
        amount = int(category["total"])
        pending_count = max(amount - done - broken, 0)
        text(0.05, category_y, title, 11, "#344054", family="montserrat", weight="bold")
        bar_x, bar_y, bar_max_width, bar_height = 0.37, category_y - 0.012, 0.30, 0.014
        full_width = bar_max_width * amount / max_category_total
        segment_x = bar_x
        for count, color in ((done, "#0A48AA"), (broken, "#F37C04"), (pending_count, "#CBD5E1")):
            segment_width = full_width * count / amount if amount else 0
            if segment_width:
                axis.add_patch(FancyBboxPatch((segment_x, bar_y), segment_width, bar_height,
                                              boxstyle="round,pad=0.001,rounding_size=0.004",
                                              linewidth=0, facecolor=color))
                segment_x += segment_width
        text(0.71, category_y, f"{rate:.1%}".replace(".", ","), 12, "#E87524", family="montserrat", weight="bold")
        text(0.82, category_y, f"{broken} improdutivas · {amount} O.S.", 9, "#64748B")
        category_y -= 0.04

    panel(0.025, monitor_panel_bottom, 0.95, 0.535 - monitor_panel_bottom)
    text(0.05, 0.51, "RESUMO COMPLETO POR MONITOR", 15, "#012869", family="montserrat", weight="bold")
    axis.add_patch(FancyBboxPatch((0.045, 0.466), 0.91, 0.027, boxstyle="round,pad=0.002,rounding_size=0.004",
                                  linewidth=0, facecolor="#012869"))
    axis.add_patch(FancyBboxPatch((0.045, 0.463), 0.91, 0.003, boxstyle="round,pad=0.001,rounding_size=0.001",
                                  linewidth=0, facecolor="#F37C04"))
    headers = [(0.05, "MONITOR"), (0.31, "TÉC."), (0.38, "MÉDIA"), (0.47, "ROTA"),
               (0.55, "PROJ."), (0.63, "EXEC."), (0.70, "ADESÃO"), (0.78, "IMPROD."),
               (0.85, "PEND."), (0.92, "QUEBRA")]
    for x, label in headers:
        text(x, 0.48, label, 8.5, "#FFFFFF", family="montserrat", weight="bold")
    row_y = 0.45
    row_step = table_row_step
    table_font_size = max(7.5, min(10, 80 / max(len(monitor_rows), 1)))
    for row_index, row in enumerate(monitor_rows):
        if row_index % 2:
            axis.add_patch(FancyBboxPatch((0.045, row_y - 0.01), 0.91, row_step,
                                          boxstyle="round,pad=0.001,rounding_size=0.002",
                                          linewidth=0, facecolor="#F8FAFD"))
        text(0.05, row_y, str(row["Monitor"])[:30], table_font_size, "#172033", family="montserrat", weight="bold")
        values = [
            (0.31, str(row["Técnicos"])),
            (0.38, str(row["Média O.S./técnico"])),
            (0.47, str(row["Rota concluída"])),
            (0.55, str(row["Projeção O.S."])),
            (0.63, str(row["O.S. executadas"])),
            (0.70, str(row["ADESÃO (ND) executadas"])),
            (0.78, str(row["O.S. improdutivas"])),
            (0.85, str(row["O.S. pendentes"])),
            (0.92, str(row["Quebra"])),
        ]
        for x, value in values:
            value_color = "#E87524" if x == 0.92 else "#344054"
            text(x, row_y, value, table_font_size, value_color, weight="bold" if x == 0.92 else "normal")
        axis.plot([0.045, 0.955], [row_y - 0.012, row_y - 0.012], color="#E2E8F0", linewidth=0.45)
        row_y -= row_step

    panel(0.025, footer_y, 0.95, 0.095, "#082F70", edge="#0A48AA")
    text(0.05, footer_y + 0.065, f"{route_entity_label.capitalize()}: {executed_contracts} executados · {unproductive_contracts} improdutivos", 11, "#FFFFFF", family="montserrat", weight="bold")
    text(0.05, footer_y + 0.04, f"Acesse o painel completo: {DASHBOARD_PUBLIC_URL}", 10, "#FDBA74", family="montserrat", weight="bold")
    text(0.05, footer_y + 0.015, "Retornos, cancelados, suspensos e não concluídos não entram nos indicadores.", 9, "#DBEAFE")

    output = BytesIO()
    canvas.print_png(output)
    return output.getvalue()


def render_native_image_share(image_bytes: bytes, share_text: str, share_url: str) -> None:
    """Invoca o compartilhamento nativo do navegador anexando o PNG como arquivo."""
    image_b64 = base64.b64encode(image_bytes).decode("ascii")
    message_b64 = base64.b64encode(share_text.encode("utf-8")).decode("ascii")
    title = base64.b64encode("Dashboard ABCDM".encode("utf-8")).decode("ascii")
    html = f"""
    <div style="font-family:Roboto,Arial,sans-serif">
      <button id="share" style="width:100%;height:48px;border:0;border-radius:9px;background:#012869;
        color:#fff;font-size:15px;font-weight:700;cursor:pointer">
        📤 Enviar imagem pelo WhatsApp
      </button>
      <div id="fallback" style="display:none;margin-top:8px;font-size:12px;color:#475569">
        Este navegador não permite anexar arquivos pelo compartilhamento direto.
        Baixe a imagem e anexe-a manualmente. <a href="{escape(share_url, quote=True)}" target="_blank"
        rel="noopener" style="color:#012869">Abrir WhatsApp com o resumo</a>.
      </div>
      <div id="status" role="status" style="margin-top:6px;font-size:12px;color:#475569"></div>
    </div>
    <script>
      const imageData = atob("{image_b64}");
      const imageBytes = Uint8Array.from(imageData, character => character.charCodeAt(0));
      const reportFile = new File([imageBytes], "dashboard_rota.png", {{ type: "image/png" }});
      const message = new TextDecoder().decode(Uint8Array.from(atob("{message_b64}"), c => c.charCodeAt(0)));
      const title = new TextDecoder().decode(Uint8Array.from(atob("{title}"), c => c.charCodeAt(0)));
      const shareButton = document.getElementById("share");
      const status = document.getElementById("status");
      const fallback = document.getElementById("fallback");
      if (!(navigator.share && navigator.canShare && navigator.canShare({{ files: [reportFile] }}))) {{
        shareButton.disabled = true;
        shareButton.style.opacity = "0.55";
        shareButton.style.cursor = "not-allowed";
        fallback.style.display = "block";
      }}
      shareButton.addEventListener("click", async () => {{
        try {{
          await navigator.share({{ files: [reportFile], title, text: message }});
          status.textContent = "Imagem enviada ao menu de compartilhamento. Escolha WhatsApp para anexá-la à conversa.";
        }} catch (error) {{
          if (error.name !== "AbortError") {{
            status.textContent = "Não foi possível abrir o compartilhamento. Baixe a imagem e anexe-a manualmente.";
            fallback.style.display = "block";
          }}
        }}
      }});
    </script>
    """
    st.iframe(html, width="stretch", height=86, alt="Botão de compartilhamento nativo da imagem do dashboard")


def render_projection_page(
    activities: pd.DataFrame,
    contract_column: str | None,
    baixa_column: str | None,
    source_name: str,
    resumo_tab=None,
    detalhe_tab=None,
) -> None:
    data = activities.copy()
    status_key = data["Status da Atividade"].map(normalize_header)
    os_type_column = find_column(list(data.columns), "Tipo de OS")
    os_type_key = (
        data[os_type_column].map(normalize_header)
        if os_type_column
        else pd.Series("", index=data.index, dtype="string")
    )
    excluded = status_key.map(
        lambda value: isinstance(value, str)
        and any(
            marker in value
            for marker in ("cancel", "retorn", "suspens", "nao conclu")
        )
    ) | os_type_key.isin({"cancelado", "saiu do toa", "retorno"})
    data = data.loc[~excluded].copy()
    status_key = data["Status da Atividade"].map(normalize_header)
    if os_type_column:
        os_type_key = data[os_type_column].map(normalize_header)
    else:
        os_type_key = pd.Series("", index=data.index, dtype="string")
    if baixa_column and "_StatusBaixa" in data:
        baixa_key = data["_StatusBaixa"].map(normalize_header)
    else:
        baixa_key = pd.Series("", index=data.index, dtype="string")

    data["_Improdutiva"] = (
        baixa_key.eq("nao executada")
        | os_type_key.eq("improdutiva")
        | status_key.str.contains("improdutiv", regex=False)
    )
    data["_Executada"] = (
        baixa_key.eq("executada")
        | os_type_key.eq("produtiva")
        | status_key.str.contains("conclu|execut", regex=True)
    ) & ~data["_Improdutiva"]
    data["_Pendente"] = ~(data["_Executada"] | data["_Improdutiva"])
    os_type_column = find_column(list(data.columns), "Tipo O.S")
    work_skill_column = find_column(list(data.columns), "Habilidade de Trabalho")

    def column_contains(column: str | None, text: str) -> pd.Series:
        if column is None:
            return pd.Series(False, index=data.index)
        return data[column].astype("string").fillna("").map(normalize_header).str.contains(
            text, regex=False
        )

    data["_NovosDomicilios"] = column_contains(os_type_column, "adesao")
    data["_PME"] = data["_NovosDomicilios"] & column_contains(
        work_skill_column, "pme"
    )
    data["_Migracao"] = column_contains(os_type_column, "pacote") & column_contains(
        work_skill_column, "pon"
    )

    dates = sorted(
        (value for value in data["Data"].unique() if str(value).strip()),
        key=lambda value: (
            pd.to_datetime(value, dayfirst=True, errors="coerce")
            if not pd.isna(pd.to_datetime(value, dayfirst=True, errors="coerce"))
            else pd.Timestamp.min
        ),
    )
    if not dates:
        st.info("O CSV não contém datas para montar o acompanhamento da rota.")
        return

    selected_date = dates[-1]
    projected_average = 5.3
    target_break_percent = 20

    day = data.loc[data["Data"].eq(selected_date)].copy()
    route_technicians = entity_set(day, "Recurso")
    technician_count = len(route_technicians)
    day_orders = day.assign(
        _ProjectionPriority=day["_Executada"].astype(int) * 2
        + day["_Improdutiva"].astype(int)
    )
    day_orders = (
        day_orders.sort_values("_ProjectionPriority", ascending=False, kind="stable")
        .drop_duplicates("Número da WO", keep="first")
        .drop(columns="_ProjectionPriority")
    )
    order_ids = clean_text(day_orders["Número da WO"])
    valid_order_ids = is_present(order_ids)
    day_orders = day_orders.loc[valid_order_ids].copy()
    total_orders = count_orders(day_orders)
    executed_orders = count_orders(day_orders, day_orders["_Executada"])
    unproductive_orders = count_orders(day_orders, day_orders["_Improdutiva"])
    pending_orders = count_orders(day_orders, day_orders["_Pendente"])
    route_completion = executed_orders / total_orders if total_orders else 0.0
    projected_orders = round(technician_count * projected_average)
    area_column = find_column(list(day.columns), "area") or "Cidade"
    area_values = clean_text(day[area_column]) if area_column in day.columns else pd.Series(dtype="string")
    areas_count = int(area_values[is_present(area_values)].nunique())

    if contract_column:
        overall_break, executed_contracts, unproductive_contracts = break_rate(
            day_orders, contract_column
        )
    else:
        overall_break, executed_contracts, unproductive_contracts = break_rate(day_orders, None)
    route_entity_label = "contratos" if contract_column else "O.S."

    area_chip_label = "cidades" if area_column == "Cidade" else "áreas"
    monitor_lookup = technician_monitor_lookup()
    route_login_column = find_column(list(day.columns), "Login do Técnico")

    def monitor_for_technician(row: pd.Series) -> str:
        match_values = [
            row[route_login_column] if route_login_column else "",
            row["Recurso"],
        ]
        for value in match_values:
            key = normalize_header(str(value).strip())
            if key in monitor_lookup:
                return monitor_lookup[key]
        return "Não mapeado"

    day["_Monitor"] = day.apply(monitor_for_technician, axis=1)
    day_orders["_Monitor"] = day_orders.apply(monitor_for_technician, axis=1)
    technicians_by_monitor = day.groupby("_Monitor")["Recurso"].nunique()
    monitor_rows: list[dict[str, object]] = []
    for monitor, group in day_orders.groupby("_Monitor", dropna=False):
        techs = int(technicians_by_monitor.get(monitor, 0))
        group_executed = count_orders(group, group["_Executada"])
        group_unproductive = count_orders(group, group["_Improdutiva"])
        group_pending = count_orders(group, group["_Pendente"])
        group_completion = group_executed / count_orders(group) if count_orders(group) else 0.0
        group_break, _, _ = break_rate(group, contract_column)
        group_adhesion = count_orders(
            group,
            group["_Executada"] & group["_NovosDomicilios"],
        )
        monitor_rows.append(
            {
                "Monitor": monitor,
                "Técnicos": techs,
                "Média O.S./técnico": round(group_executed / techs, 1) if techs else 0,
                "Rota concluída": f"{group_completion:.1%}".replace(".", ","),
                "Projeção O.S.": round(techs * projected_average),
                "O.S. executadas": group_executed,
                "ADESÃO (ND) executadas": group_adhesion,
                "O.S. improdutivas": group_unproductive,
                "O.S. pendentes": group_pending,
                "Quebra": f"{group_break:.1%}".replace(".", ","),
            }
        )

    # Padrão Resumo + Detalhe: a aba Resumo concentra os indicadores da rota;
    # a aba Detalhe traz o resumo por monitor e o compartilhamento.
    if resumo_tab is None or detalhe_tab is None:
        resumo_tab, detalhe_tab = st.tabs(
            [
                ":material/analytics: Resumo",
                ":material/groups: Detalhe",
            ]
        )
    with resumo_tab:
        render_totale_overview_bar(
            technician_count,
            projected_average,
            overall_break,
            areas_count,
            area_chip_label,
        )

        hero_columns = st.columns(2)
        with hero_columns[0]:
            render_totale_metric_card(
                "Rota concluída",
                f"{route_completion:.1%}".replace(".", ","),
                accent="green",
                caption=f"{executed_orders} de {total_orders} O.S.",
            )
        with hero_columns[1]:
            render_totale_metric_card(
                "Projeção de O.S. executadas",
                f"{projected_orders:,}".replace(",", "."),
                accent="blue",
                caption=f"Meta de quebra ≤ {target_break_percent}%",
            )
        st.markdown(
            f"""
            <section class="totale-area-summary" aria-label="Áreas de atendimento">
              <span class="totale-area-label">📍&nbsp; Quantidade de {escape(area_chip_label)} de atendimento do dia</span>
              <strong>{areas_count}</strong>
            </section>
            """,
            unsafe_allow_html=True,
        )
        st.subheader("Produção da rota")
        st.progress(
            min(max(route_completion, 0.0), 1.0),
            text=f"{executed_contracts} {route_entity_label} executados · {unproductive_contracts} improdutivos",
        )

        executed_adhesion = count_orders(
            day_orders,
            day_orders["_Executada"] & day_orders["_NovosDomicilios"],
        )
        detail_columns = st.columns(3)
        detail_metrics = [
            ("ADESÃO (ND) executadas", executed_adhesion),
            ("O.S. improdutivas", unproductive_orders),
            ("O.S. pendentes", pending_orders),
        ]
        for column, (label, value) in zip(detail_columns, detail_metrics):
            with column:
                render_totale_metric_card(
                    label,
                    value,
                    accent="blue",
                )

        category_specs = [
            ("Quebra de novos domicílios", "_NovosDomicilios", "orange"),
            ("Quebra PME", "_PME", "navy"),
            ("Quebra de migração", "_Migracao", "blue"),
        ]
        category_columns = st.columns(3)
        category_summary: list[dict[str, object]] = []
        for column, (title, category_column, accent) in zip(category_columns, category_specs):
            category_mask = day_orders[category_column].fillna(False)
            category_rows = day_orders.loc[category_mask]
            category_executed = count_orders(category_rows, category_rows["_Executada"])
            category_unproductive = count_orders(category_rows, category_rows["_Improdutiva"])
            denominator = category_executed + category_unproductive
            category_rate = category_unproductive / denominator if denominator else 0.0
            category_summary.append(
                {
                    "title": title,
                    "rate": category_rate,
                    "executed": category_executed,
                    "unproductive": category_unproductive,
                    "total": count_orders(category_rows),
                }
            )
            with column:
                render_totale_break_card(
                    title,
                    category_rate,
                    category_unproductive,
                    count_orders(category_rows),
                    accent,
                )

    with detalhe_tab:
        st.subheader("Resumo por monitor")
        monitor_table = pd.DataFrame(monitor_rows)
        render_professional_dataframe(
            monitor_table,
            alt="Resumo por monitor com técnicos, projeção, produtividade e quebra",
            column_config={
                "Monitor": st.column_config.TextColumn("Monitor", width="medium"),
                "Técnicos": st.column_config.NumberColumn("Técnicos", format="localized"),
                "Quebra": st.column_config.TextColumn("Quebra", width="small"),
            },
        )
        public_url = DASHBOARD_PUBLIC_URL.strip().rstrip("/")
        report_image = build_projection_share_image(
            selected_date=selected_date,
            source_name=source_name,
            technicians=technician_count,
            areas=areas_count,
            total_orders=total_orders,
            completion=route_completion,
            projection=projected_orders,
            executed=executed_orders,
            adhesion=executed_adhesion,
            unproductive=unproductive_orders,
            pending=pending_orders,
            break_rate_value=overall_break,
            target_break_percent=target_break_percent,
            route_entity_label=route_entity_label,
            executed_contracts=executed_contracts,
            unproductive_contracts=unproductive_contracts,
            category_rows=category_summary,
            monitor_rows=monitor_rows,
        )
        parsed_url = urlparse(public_url)
        if parsed_url.scheme in {"http", "https"} and parsed_url.hostname not in {
            "localhost", "127.0.0.1", "0.0.0.0"
        }:
            monitor_summary = "\n".join(
                f"• {row['Monitor']}: {row['Técnicos']} técnicos · "
                f"projeção {row['Projeção O.S.']} · média {row['Média O.S./técnico']} O.S./técnico · "
                f"rota {row['Rota concluída']} · executadas {row['O.S. executadas']} · "
                f"adesões {row['ADESÃO (ND) executadas']} · improdutivas {row['O.S. improdutivas']} · "
                f"pendentes {row['O.S. pendentes']} · quebra {row['Quebra']}"
                for row in monitor_rows
            )
            share_text = (
                f"📊 ACOMPANHAMENTO E PROJEÇÃO — {selected_date}\n"
                f"Fonte: {source_name}\n\n"
                f"RESUMO DA ROTA\n"
                f"Técnicos: {technician_count} · Áreas atendidas: {areas_count}\n"
                f"O.S. na rota: {total_orders} · Rota concluída: {route_completion:.1%}\n"
                f"Projeção de O.S. executadas: {projected_orders} "
                f"(média prevista {projected_average:.1f} por técnico)\n"
                f"Executadas: {executed_orders} · Adesões (ND): {executed_adhesion} · "
                f"Improdutivas: {unproductive_orders} · Pendentes: {pending_orders}\n"
                f"Quebra geral: {overall_break:.1%} · Meta de quebra: até {target_break_percent}%\n"
                f"{route_entity_label.capitalize()}: {executed_contracts} executados · "
                f"{unproductive_contracts} improdutivos\n\n"
                f"QUEBRA POR TIPO DE SERVIÇO\n"
                + "\n".join(
                    f"{category['title']}: quebra {float(category['rate']):.1%} · "
                    f"{category['unproductive']} improdutivas / {category['total']} O.S."
                    for category in category_summary
                )
                + "\n\n"
                f"RESUMO COMPLETO POR MONITOR\n{monitor_summary}\n\n"
                f"Acessar dashboard completo: {public_url}\n"
                "Retornos, cancelados, suspensos e não concluídos ficam fora dos indicadores."
            )
            share_url = "https://wa.me/?" + urlencode({"text": share_text})
            share_columns = st.columns([1, 1])
            with share_columns[0]:
                render_native_image_share(report_image, share_text, share_url)
            with share_columns[1]:
                st.download_button(
                    "Baixar imagem completa do dashboard",
                    data=report_image,
                    file_name=f"dashboard_rota_{selected_date.replace('/', '-')}.png",
                    mime="image/png",
                    icon=":material/download:",
                    use_container_width=True,
                )
            st.caption(
                "No celular, o compartilhamento nativo anexa o PNG: escolha WhatsApp e depois a conversa. "
                "O navegador ainda exige sua confirmação antes de enviar."
            )
        else:
            st.info(
                "Para compartilhar o dashboard completo pelo WhatsApp, configure "
                "`dashboard_public_url` em `.streamlit/secrets.toml` com o endereço "
                "público do painel."
            )
        st.caption(
            f"{route_entity_label.capitalize()}: {executed_contracts} executados · "
            f"{unproductive_contracts} improdutivos"
        )
        if not baixa_column:
            st.warning("A projeção não encontrou uma coluna de código de baixa; O.S. improdutivas podem não estar classificadas.")
        st.caption(
            "Retornos, cancelados, suspensos e não concluídos ficam fora dos indicadores."
        )
        st.caption(f"Fonte: {source_name} · Data selecionada: {selected_date}")


def render_overview(activities: pd.DataFrame) -> None:
    chart_columns = st.columns(2)
    status_series = clean_text(activities["Status da Atividade"])
    status_series = status_series.where(is_present(status_series), "Não informado")
    status_data = (
        status_series
        .value_counts()
        .rename_axis("Status")
        .reset_index(name="Atividades")
    )
    # Fatias pequenas não cabem no rótulo; o número delas fica só no tooltip.
    status_share = (
        status_data["Atividades"] / status_data["Atividades"].sum()
        if not status_data.empty
        else pd.Series(dtype="float64")
    )
    status_data["Rótulo"] = status_data["Atividades"].astype(str).where(
        status_share >= PIE_LABEL_MIN_SHARE, ""
    )

    type_series = clean_text(activities["Tipo de Atividade.1"])
    typed_activities = type_series[is_present(type_series)]
    untyped_count = count_orders_without_value(activities, "Tipo de Atividade.1")
    activity_data = (
        typed_activities.value_counts()
        .rename_axis("Tipo de atividade")
        .reset_index(name="Atividades")
        .sort_values("Atividades", ascending=True)
        .tail(10)
    )

    with chart_columns[0]:
        with st.container(border=True):
            st.subheader("Atividades por status")
            st.echarts_chart(
                {
                    "color": [
                        STATUS_COLORS.get(status, TOTALE_PALETTE[index % len(TOTALE_PALETTE)])
                        for index, status in enumerate(status_data["Status"])
                    ],
                    "dataset": {"source": status_data},
                    "tooltip": {"trigger": "item"},
                    "legend": {"bottom": 0},
                    "series": [
                        {
                            "type": "pie",
                            "center": ["50%", "45%"],
                            "radius": ["42%", "68%"],
                            "label": {
                                "position": "inside",
                                "formatter": "{@Rótulo}",
                                "color": "#FFFFFF",
                                "fontWeight": "bold",
                                "textBorderColor": "#262730",
                                "textBorderWidth": 2,
                            },
                            "encode": {
                                "itemName": "Status",
                                "value": "Atividades",
                            },
                        }
                    ],
                },
                height=360,
                alt="Quantidade de atividades em cada status selecionado",
            )

    with chart_columns[1]:
        with st.container(border=True):
            st.subheader("Principais tipos de atividade")
            if activity_data.empty:
                st.info("Nenhuma atividade com tipo informado.")
            else:
                st.echarts_chart(
                    {
                        "dataset": {"source": activity_data},
                        "tooltip": {"trigger": "axis", "valueFormatter": "%d"},
                        "grid": {"left": 12, "right": 36, "top": 12, "bottom": 12},
                        "xAxis": {"type": "value", "minInterval": 1},
                        "yAxis": {
                            "type": "category",
                            "inverse": True,
                            "axisLabel": {"width": 190, "overflow": "truncate"},
                        },
                        "series": [
                            {
                                "type": "bar",
                                "itemStyle": {"color": TOTALE_ORANGE, "borderRadius": [0, 6, 6, 0]},
                                "encode": {
                                    "x": "Atividades",
                                    "y": "Tipo de atividade",
                                },
                                "label": {"show": True, "position": "right", "color": TOTALE_NAVY},
                            }
                        ],
                    },
                    height=360,
                    alt="Tipos de atividade mais frequentes entre os resultados",
                )
            if untyped_count:
                st.caption(
                    f"{format_integer(untyped_count)} OS sem tipo informado "
                    f"{'não aparece' if untyped_count == 1 else 'não aparecem'} "
                    "no gráfico."
                )


def render_technicians(activities: pd.DataFrame) -> None:
    summary = summarize_by(activities, "Recurso", "Técnico")
    if summary.empty:
        st.info("Nenhuma atividade com técnico informado.")
        return
    summary["Tipo mais frequente"] = (
        summary["Técnico"]
        .map(most_frequent_type(activities, "Recurso"))
        .astype("string")
        .fillna("—")
    )

    # Prioriza o login enviado na atividade; bases antigas ainda podem cruzar por nome/RE.
    assets = load_asset_snapshot()
    technician_login_column = find_column(list(activities.columns), "Login do Técnico")
    login_join_column: str | None = None
    if technician_login_column:
        login_values = clean_text(activities[technician_login_column])
        login_rows = activities.loc[is_present(login_values), ["Recurso"]].copy()
        login_rows["_LoginAtividade"] = login_values.loc[login_rows.index]
        login_by_resource = login_rows.drop_duplicates("Recurso").set_index("Recurso")[
            "_LoginAtividade"
        ]
        login_join_column = "_LoginParaJoin"
        summary[login_join_column] = summary["Técnico"].map(login_by_resource)
    summary = attach_assets(summary, assets, login_column=login_join_column)
    if login_join_column:
        summary = summary.drop(columns=[login_join_column])
    unlisted = (
        summary.loc[summary[ASSET_FLAG_COLUMN] == NOT_LISTED_LABEL, "Técnico"].tolist()
        if assets is not None
        else []
    )

    missing_count = count_orders_without_value(activities, "Recurso")
    if missing_count:
        st.caption(
            f"{format_integer(missing_count)} OS sem técnico informado "
            f"{'fica' if missing_count == 1 else 'ficam'} fora deste resumo."
        )

    with st.container(horizontal=True):
        st.metric("Técnicos", format_integer(len(summary)))
        st.metric(
            "OS por técnico",
            format_decimal(summary["Total"].mean()),
            help="Média de OS por técnico no recorte atual.",
        )
        st.metric("Conclusão", format_percent(completion_rate(summary)))
        st.metric(
            "Tempo médio por OS",
            format_duration(mean_duration(summary)),
            help=timing_help(summary),
        )
        if assets is not None:
            st.metric(
                "Fora da lista",
                format_integer(len(unlisted)),
                help="Técnicos com OS neste recorte que não aparecem na lista de ativos.",
            )

    chart_data = summary.head(CHART_ROW_LIMIT)
    if len(summary) > CHART_ROW_LIMIT:
        st.caption(
            f"Os gráficos mostram os {CHART_ROW_LIMIT} técnicos com mais OS; "
            "a tabela lista todos."
        )

    chart_columns = st.columns(2)
    with chart_columns[0]:
        with st.container(border=True):
            st.subheader("OS por técnico")
            st.echarts_chart(
                status_chart(chart_data, "Técnico"),
                height=chart_height(len(chart_data)),
                alt="Quantidade de OS por técnico, separada por status",
            )
    with chart_columns[1]:
        with st.container(border=True):
            st.subheader("Tempo médio por técnico")
            timed_data = chart_data.dropna(subset=["Tempo médio (min)"])
            if timed_data.empty:
                st.info("Nenhuma OS com início e fim preenchidos.")
            else:
                st.echarts_chart(
                    duration_chart(timed_data, "Técnico"),
                    height=chart_height(len(timed_data)),
                    alt="Tempo médio de atendimento por técnico, em minutos",
                )

    st.subheader("Resumo por técnico")
    extra_columns = ["Tipo mais frequente"]
    front_columns: list[str] = []
    column_config = summary_column_config("Técnico", width=160)
    column_config["Tipo mais frequente"] = st.column_config.TextColumn(
        "Tipo mais frequente", width=130
    )
    if assets is None:
        st.warning(
            "A lista de ativos não pôde ser lida; "
            "o resumo não mostra RE, login, monitor, base nem situação."
        )
    else:
        # Os dados cadastrais vêm logo depois do nome: são a informação nova
        # desta aba e ficariam escondidos atrás da rolagem se fossem para o fim.
        front_columns = [ASSET_FLAG_COLUMN, *ASSET_JOIN_COLUMNS]
        column_config.update(asset_column_config())
        if unlisted:
            st.warning(unlisted_message(unlisted))
        join_method = (
            "Login do Técnico ↔ Login"
            if technician_login_column
            else "nome/RE (CSV sem Login do Técnico)"
        )
        st.caption(
            f"Dados cadastrais: {ASSETS_FILE.name} · "
            f"{format_integer(len(summary) - len(unlisted))} de "
            f"{format_integer(len(summary))} técnicos na lista de ativos · "
            f"Vínculo: {join_method} · "
            f"[Abrir planilha original]({ASSETS_SHEET_URL})"
        )
    technician_table = summary_table(summary, "Técnico", extra_columns, front_columns)
    render_professional_dataframe(
        technician_table,
        column_config=column_config,
        alt="Resumo de OS, conclusão, tempo de atendimento e cadastro por técnico",
    )
    st.download_button(
        "Baixar resumo por técnico",
        data=summary_csv(summary, "Técnico", extra_columns, front_columns),
        file_name="produtividade_por_tecnico.csv",
        mime="text/csv",
        icon=":material/download:",
    )


def render_cities(activities: pd.DataFrame) -> None:
    summary = summarize_by(activities, "Cidade", "Cidade")
    if summary.empty:
        st.info("Nenhuma atividade com cidade informada.")
        return
    summary["Técnicos"] = (
        summary["Cidade"]
        .map(distinct_values(activities, "Cidade", "Recurso"))
        .fillna(0)
        .astype(int)
    )

    missing_count = count_orders_without_value(activities, "Cidade")
    if missing_count:
        st.caption(
            f"{format_integer(missing_count)} OS sem cidade informada "
            f"{'fica' if missing_count == 1 else 'ficam'} fora deste resumo."
        )

    with st.container(horizontal=True):
        st.metric("Cidades", format_integer(len(summary)))
        st.metric(
            "OS por cidade",
            format_decimal(summary["Total"].mean()),
            help="Média de OS por cidade no recorte atual.",
        )
        st.metric("Conclusão", format_percent(completion_rate(summary)))
        st.metric(
            "Tempo médio por OS",
            format_duration(mean_duration(summary)),
            help=timing_help(summary),
        )

    chart_data = summary.head(CHART_ROW_LIMIT)
    if len(summary) > CHART_ROW_LIMIT:
        st.caption(
            f"Os gráficos mostram as {CHART_ROW_LIMIT} cidades com mais OS; "
            "a tabela lista todas."
        )

    chart_columns = st.columns(2)
    with chart_columns[0]:
        with st.container(border=True):
            st.subheader("OS por cidade")
            st.echarts_chart(
                status_chart(chart_data, "Cidade"),
                height=chart_height(len(chart_data)),
                alt="Quantidade de OS por cidade, separada por status",
            )
    with chart_columns[1]:
        with st.container(border=True):
            st.subheader("Conclusão por cidade")
            st.echarts_chart(
                completion_chart(chart_data, "Cidade"),
                height=chart_height(len(chart_data)),
                alt="Taxa de conclusão das OS por cidade",
            )

    st.subheader("Mapa por endereço")
    latitude_column, longitude_column = coordinate_columns(list(activities.columns))
    if latitude_column is None or longitude_column is None:
        st.info(
            "Para posicionar cada endereço, inclua colunas de latitude e longitude "
            "no CSV/XLSX (por exemplo, `Latitude` e `Longitude`)."
        )
    else:
        address_deck, missing_coordinate_count = address_map(
            activities, latitude_column, longitude_column
        )
        if address_deck is None:
            st.info("Não há endereços com coordenadas válidas no recorte atual.")
        else:
            st.markdown(
                "<div style='display:flex;align-items:center;gap:10px;font-size:0.85rem;'>"
                "<span>Menor conclusão</span>"
                "<div style='flex:1;height:10px;border-radius:5px;background:"
                f"linear-gradient(90deg,{','.join(COMPLETION_COLORS)});'></div>"
                "<span>Maior conclusão</span>"
                "</div>",
                unsafe_allow_html=True,
            )
            st.caption(
                "Cada círculo marca um endereço; o tamanho representa o volume de O.S. "
                "e a cor indica a conclusão. Passe o mouse para ver o endereço e os números. "
                "Use coordenadas em graus decimais; em X/Y, X = longitude e Y = latitude."
            )
            st.pydeck_chart(
                address_deck,
                height=MAP_HEIGHT,
                alt="Mapa de endereços com círculos proporcionais ao volume de O.S.",
            )
        if missing_coordinate_count:
            st.caption(
                f"{format_integer(missing_coordinate_count)} registros com endereço "
                "sem coordenadas válidas ficaram fora do mapa."
            )

    st.subheader("Resumo por cidade")
    column_config = summary_column_config("Cidade", width=165)
    column_config["Técnicos"] = st.column_config.NumberColumn(
        "Técnicos",
        format="localized",
        width=70,
        help="Técnicos distintos com OS na cidade.",
    )
    city_table = summary_table(summary, "Cidade", ["Técnicos"])
    render_professional_dataframe(
        city_table,
        column_config=column_config,
        alt="Resumo de OS, conclusão e tempo de atendimento por cidade",
    )
    st.download_button(
        "Baixar resumo por cidade",
        data=summary_csv(summary, "Cidade", ["Técnicos"]),
        file_name="desempenho_por_cidade.csv",
        mime="text/csv",
        icon=":material/download:",
    )


def render_break_dashboard(activities: pd.DataFrame) -> None:
    """Detalha volume e taxa de O.S. improdutivas por motivo, técnico ou cidade."""
    orders = prepare_dashboard_orders(activities)
    known = orders.loc[
        orders["_ResultadoOSError"].isin(["Executada", "Improdutiva"])
    ]
    if known.empty:
        st.info("Não há O.S. executadas ou improdutivas identificáveis neste recorte.")
        if "_StatusBaixa" not in activities:
            st.warning("Inclua os códigos de baixa no CSV para detalhar os motivos.")
        return

    unproductive_count = int(known.loc[known["_ResultadoOSError"].eq("Improdutiva"), "_DashboardWO"].nunique())
    executed_count = int(known.loc[known["_ResultadoOSError"].eq("Executada"), "_DashboardWO"].nunique())
    assessed_count = unproductive_count + executed_count
    overall_rate = unproductive_count / assessed_count if assessed_count else 0.0
    metrics = st.columns(3)
    metrics[0].metric("O.S. improdutivas", format_integer(unproductive_count))
    metrics[1].metric("O.S. avaliadas", format_integer(assessed_count))
    metrics[2].metric("Taxa de quebra", format_percent(overall_rate))

    dimension_label = st.selectbox(
        "Detalhar quebras por",
        ["Motivo / código de baixa", "Técnico", "Cidade"],
        help="A taxa é O.S. improdutivas ÷ (O.S. improdutivas + executadas).",
    )
    dimension = {
        "Motivo / código de baixa": "_MotivoQuebra",
        "Técnico": "Recurso",
        "Cidade": "Cidade",
    }[dimension_label]
    summary = break_summary(orders, dimension)
    if summary.empty:
        st.info("Não há dados suficientes para este detalhamento.")
        return

    chart_data = summary.head(CHART_ROW_LIMIT)
    with st.container(border=True):
        st.subheader(f"O.S. improdutivas por {dimension_label.lower()}")
        st.echarts_chart(
            {
                "color": [TOTALE_ORANGE, TOTALE_NAVY],
                "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
                "grid": {"left": 12, "right": 52, "top": 12, "bottom": 12, "containLabel": True},
                "xAxis": {"type": "value", "minInterval": 1},
                "yAxis": {
                    "type": "category",
                    "inverse": True,
                    "data": chart_data[dimension].astype(str).tolist(),
                    "axisLabel": {"width": 240, "overflow": "truncate"},
                },
                "series": [
                    {
                        "name": "O.S. improdutivas",
                        "type": "bar",
                        "data": chart_data["O.S. improdutivas"].astype(int).tolist(),
                        "barMaxWidth": 28,
                        "itemStyle": {"color": TOTALE_ORANGE, "borderRadius": [0, 6, 6, 0]},
                        "label": {"show": True, "position": "right", "color": TOTALE_NAVY},
                    }
                ],
            },
            height=chart_height(len(chart_data)),
            alt=f"O.S. improdutivas por {dimension_label.lower()}",
        )

    table = summary.rename(columns={dimension: dimension_label})
    break_column_config = {
        dimension_label: st.column_config.TextColumn(dimension_label, width="large"),
        "O.S. improdutivas": st.column_config.NumberColumn(
            "O.S. improdutivas", format="localized", width="medium"
        ),
        "O.S. executadas": st.column_config.NumberColumn(
            "O.S. executadas", format="localized", width="medium"
        ),
        "O.S. avaliadas": st.column_config.NumberColumn(
            "O.S. avaliadas", format="localized", width="medium"
        ),
        "Taxa de quebra": st.column_config.ProgressColumn(
            "Taxa de quebra",
            format="percent",
            min_value=0,
            max_value=1,
            color=TOTALE_ORANGE,
            width="medium",
        ),
    }
    st.subheader("Detalhamento")
    render_professional_dataframe(
        table,
        column_config=break_column_config,
        alt=f"Volume e taxa de quebra por {dimension_label.lower()}",
    )
    st.download_button(
        "Baixar análise de quebras",
        data=table.to_csv(index=False).encode("utf-8-sig"),
        file_name="analise_de_quebras.csv",
        mime="text/csv",
        icon=":material/download:",
    )
    if "_StatusBaixa" not in activities:
        st.caption("Sem código de baixa, motivos sem descrição aparecem como não informados.")


def render_demand_heatmap(activities: pd.DataFrame) -> None:
    """Mapa de calor por dia e pelas três janelas de atendimento definidas."""
    matrix, missing_time, missing_date = demand_heatmap(activities)
    if matrix.empty:
        st.info("Não há O.S. com data e número dentro das faixas de 08:00 a 18:00.")
        return

    period = st.selectbox(
        "Janela do histórico",
        ["Últimos 7 dias", "Últimos 14 dias", "Últimos 30 dias", "Todo o período"],
        index=2,
    )
    days = {"Últimos 7 dias": 7, "Últimos 14 dias": 14, "Últimos 30 dias": 30}.get(period)
    if days is not None and len(matrix) > days:
        matrix = matrix.tail(days)
    counts = matrix.to_numpy(dtype=int)
    total = int(counts.sum())
    if total == 0:
        st.info("Nenhuma O.S. caiu nas faixas de horário configuradas.")
        return

    peak_period = str(matrix.sum(axis=0).idxmax())
    peak_day = str(matrix.sum(axis=1).idxmax())
    metrics = st.columns(3)
    metrics[0].metric("O.S. nas faixas", format_integer(total))
    metrics[1].metric("Faixa mais movimentada", peak_period)
    metrics[2].metric("Dia de maior demanda", peak_day)

    labels = matrix.index.astype(str).tolist()
    periods = list(matrix.columns.astype(str))
    heat_values = [
        [day_index, period_index, int(counts[day_index, period_index])]
        for day_index in range(len(labels))
        for period_index in range(len(periods))
    ]
    with st.container(border=True):
        st.subheader("Demanda por dia e faixa de início")
        st.echarts_chart(
            {
                "tooltip": {
                    "position": "top",
                    "formatter": "function (p) { return p.name || (p.value[0] + ' · ' + p.value[1] + ': ' + p.value[2] + ' O.S.'); }",
                },
                "grid": {"left": 12, "right": 16, "top": 16, "bottom": 66, "containLabel": True},
                "xAxis": {
                    "type": "category",
                    "data": labels,
                    "splitArea": {"show": True},
                    "axisLabel": {"rotate": 35, "interval": "auto"},
                },
                "yAxis": {"type": "category", "data": periods, "inverse": True, "splitArea": {"show": True}},
                "visualMap": {
                    "min": 0,
                    "max": max(1, int(counts.max())),
                    "calculable": False,
                    "orient": "horizontal",
                    "left": "center",
                    "bottom": 4,
                    "inRange": {"color": ["#EAF0F8", TOTALE_BLUE, TOTALE_NAVY, TOTALE_ORANGE]},
                },
                "series": [
                    {
                        "name": "O.S.",
                        "type": "heatmap",
                        "data": heat_values,
                        "label": {"show": len(labels) <= 14, "color": "#FFFFFF", "fontWeight": 700},
                        "emphasis": {"itemStyle": {"shadowBlur": 8, "shadowColor": "rgba(1,40,105,0.35)"}},
                    }
                ],
            },
            height=max(310, min(560, 220 + 28 * len(labels))),
            alt="Mapa de calor de O.S. por dia e faixa de horário",
        )

    display_matrix = matrix.copy()
    display_matrix.index.name = "Data"
    heat_table = display_matrix.reset_index()
    heat_column_config: dict[str, Any] = {
        "Data": st.column_config.TextColumn("Data", width="medium", pinned=True)
    }
    max_heat_value = max(1, int(counts.max()))
    heat_column_config.update(
        {
            label: st.column_config.ProgressColumn(
                label,
                format="localized",
                min_value=0,
                max_value=max_heat_value,
                color=TOTALE_ORANGE,
                width="medium",
            )
            for label in periods
        }
    )
    render_professional_dataframe(
        heat_table,
        column_config=heat_column_config,
        alt="Quantidade de O.S. por data e faixa de horário",
    )
    if missing_time or missing_date:
        st.caption(
            f"Fora do mapa: {format_integer(missing_time)} registros sem início válido "
            f"ou fora das faixas (08:00–18:00), e {format_integer(missing_date)} sem data."
        )


def render_team_load(activities: pd.DataFrame) -> None:
    """Compara carga diária por técnico e identifica desvios relativos à equipe."""
    summary, daily = workload_summary(activities)
    if summary.empty:
        st.info("Não há O.S. com técnico e data para calcular a carga da equipe.")
        return

    high_count = int(summary["Carga relativa"].eq("Alta").sum())
    low_count = int(summary["Carga relativa"].eq("Baixa").sum())
    average_orders = float(daily["O.S. atribuídas"].mean())
    metrics = st.columns(4)
    metrics[0].metric("Técnicos analisados", format_integer(len(summary)))
    metrics[1].metric("O.S. médias / técnico-dia", format_decimal(average_orders))
    metrics[2].metric("Carga alta", format_integer(high_count))
    metrics[3].metric("Carga baixa", format_integer(low_count))

    chart_data = summary.head(CHART_ROW_LIMIT)
    chart_colors = [
        TOTALE_ORANGE if load == "Alta" else TOTALE_BLUE if load == "Baixa" else TOTALE_NAVY
        for load in chart_data["Carga relativa"]
    ]
    with st.container(border=True):
        st.subheader("Média de O.S. por dia ativo")
        st.echarts_chart(
            {
                "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
                "grid": {"left": 12, "right": 54, "top": 12, "bottom": 12, "containLabel": True},
                "xAxis": {"type": "value", "minInterval": 1},
                "yAxis": {
                    "type": "category",
                    "inverse": True,
                    "data": chart_data["Recurso"].astype(str).tolist(),
                    "axisLabel": {"width": 180, "overflow": "truncate"},
                },
                "series": [
                    {
                        "name": "O.S./dia ativo",
                        "type": "bar",
                        "data": [
                            {"value": round(float(value), 2), "itemStyle": {"color": color}}
                            for value, color in zip(chart_data["O.S./dia ativo"], chart_colors)
                        ],
                        "barMaxWidth": 26,
                        "label": {"show": True, "position": "right", "color": TOTALE_NAVY, "formatter": "{c}"},
                    }
                ],
            },
            height=chart_height(len(chart_data)),
            alt="Média de ordens por dia ativo, colorida por faixa de carga relativa",
        )

    table = summary.rename(
        columns={"Recurso": "Técnico", "Índice de carga": "Índice vs. equipe"}
    )
    st.subheader("Equilíbrio de carga por técnico")
    team_column_config = {
        "Técnico": st.column_config.TextColumn("Técnico", width="large", pinned=True),
        "O.S. totais": st.column_config.NumberColumn("O.S. totais", format="localized"),
        "O.S./dia ativo": st.column_config.NumberColumn("O.S./dia ativo", format="%.1f"),
        "Executadas/dia": st.column_config.NumberColumn("Executadas/dia", format="%.1f"),
        "Índice vs. equipe": st.column_config.ProgressColumn(
            "Índice vs. equipe",
            format="percent",
            min_value=0,
            max_value=2,
            color=TOTALE_BLUE,
            help="100% corresponde à média diária da equipe; valores altos indicam sobrecarga relativa.",
        ),
        "Carga relativa": st.column_config.TextColumn("Carga relativa", width="medium"),
    }
    render_professional_dataframe(
        table,
        column_config=team_column_config,
        highlight_column="Carga relativa",
        alt="Carga, produção média e comparação com a média diária da equipe por técnico",
    )
    st.caption(
        "Carga alta = acima de 130% da média diária da equipe; carga baixa = abaixo de 70%. "
        "É um indicador relativo de alocação, não horas ociosas: para medir capacidade real, "
        "é necessário informar escala, jornada ou capacidade planejada por técnico."
    )
    if len(summary) > CHART_ROW_LIMIT:
        st.caption(f"O gráfico mostra os {CHART_ROW_LIMIT} técnicos com maior volume; a tabela inclui todos.")


def activity_column_config(
    show_date: bool, contract_column: str | None, baixa_column: str | None
) -> dict:
    """Larguras fixas para a lista caber na tela sem rolagem horizontal."""
    config = {
        "Técnico": st.column_config.TextColumn("Técnico", width=152, pinned=True),
        "Status": st.column_config.TextColumn("Status", width=105),
        "Tipo de atividade": st.column_config.TextColumn("Tipo de atividade", width=148),
        "Cidade": st.column_config.TextColumn("Cidade", width=158),
        "Número da O.S.": st.column_config.TextColumn("Número da O.S.", width=110),
        "Início": st.column_config.TextColumn("Início", width=58),
        "Fim": st.column_config.TextColumn("Fim", width=52),
        # O endereço é o texto mais longo e fica por último: em telas estreitas,
        # é ele que sai da área visível em vez dos horários.
        "Endereço": st.column_config.TextColumn("Endereço", width=180),
    }
    if show_date:
        config["Data"] = st.column_config.TextColumn("Data", width=84)
    if contract_column:
        config["Contrato"] = st.column_config.TextColumn("Contrato", width=110)
    if baixa_column:
        config["Código / descrição da baixa"] = st.column_config.TextColumn(
            "Código / descrição da baixa", width=230
        )
        config["Situação da baixa"] = st.column_config.TextColumn(
            "Situação da baixa", width=130
        )
    return config



DEFAULT_DAILY_GOAL = PROJECTED_ORDERS_PER_TECHNICIAN
DEFAULT_AVERAGE_GOAL = 5.3
BREAK_TARGET = 0.20


def _safe_pct(numerator: float, denominator: float) -> float:
    return float(numerator) / float(denominator) if denominator else 0.0


def _status_bucket(series: pd.Series) -> pd.Series:
    normalized = series.map(normalize_header)
    bucket = pd.Series("Outros", index=series.index, dtype="object")
    bucket = bucket.where(~normalized.str.contains("conclu|execut", regex=True), "Concluída")
    bucket = bucket.where(~normalized.eq("pendente"), "Pendente")
    bucket = bucket.where(~normalized.eq("em rota"), "Em rota")
    return bucket


def _technician_goal_frame(activities: pd.DataFrame, goal: int = DEFAULT_DAILY_GOAL) -> pd.DataFrame:
    summary = summarize_by(activities, "Recurso", "Técnico")
    if summary.empty:
        return pd.DataFrame(
            columns=[
                "Técnico",
                "OS",
                "Concluída",
                "Pendente",
                "Em rota",
                "Improdutivas",
                "Conclusão",
                "Taxa de quebra",
                "Tempo médio (min)",
                "Horas em atendimento",
                "% da meta",
                "Status da meta",
            ]
        )

    orders = prepare_dashboard_orders(activities)
    if not orders.empty and "Recurso" in orders.columns:
        resource = clean_text(orders["Recurso"])
        orders = orders.loc[is_present(resource)].copy()
        orders["Recurso"] = resource.loc[orders.index]
        unproductive = (
            orders.loc[orders["_ResultadoOSError"] == "Improdutiva"]
            .groupby("Recurso")["_DashboardWO"]
            .nunique()
        )
    else:
        unproductive = pd.Series(dtype="int64")

    frame = summary.copy()
    frame["OS"] = frame["Total"].astype(int)
    frame["Improdutivas"] = frame["Técnico"].map(unproductive).fillna(0).astype(int)
    frame["% da meta"] = frame["OS"] / float(goal) if goal else 0.0
    frame["Status da meta"] = "Abaixo"
    frame.loc[frame["OS"] >= DEFAULT_AVERAGE_GOAL, "Status da meta"] = "Na média"
    frame.loc[frame["OS"] >= goal, "Status da meta"] = "Na meta"
    frame["Taxa de quebra"] = frame["Improdutivas"].div(
        frame["OS"].where(frame["OS"].ne(0))
    ).fillna(0.0)
    return frame


def render_torre_controle_dia(activities: pd.DataFrame) -> None:
    st.subheader("Torre de controle do dia")
    st.caption(
        "Visão operacional para gestão diária: volume, status, gargalos e pendências."
    )

    orders = prepare_dashboard_orders(activities)
    work_order_count = count_orders(activities)
    total_rows = len(activities)
    technicians = len(entity_set(activities, "Recurso")) if "Recurso" in activities.columns else 0
    cities = len(entity_set(activities, "Cidade")) if "Cidade" in activities.columns else 0

    executed = int(orders["_ResultadoOSError"].eq("Executada").sum()) if not orders.empty else 0
    unproductive = int(orders["_ResultadoOSError"].eq("Improdutiva").sum()) if not orders.empty else 0
    pending_os = int(orders["_ResultadoOSError"].eq("Pendente").sum()) if not orders.empty else 0
    completion = _safe_pct(executed, work_order_count)
    break_rate_value = _safe_pct(unproductive, executed + unproductive)

    missing_time = 0
    if "Início" in activities.columns and "Fim" in activities.columns:
        start_missing = ~is_present(clean_text(activities["Início"]))
        end_missing = ~is_present(clean_text(activities["Fim"]))
        missing_time = int((start_missing | end_missing).sum())

    cards = [
        ("O.S. no dia", format_integer(work_order_count), "navy"),
        ("Concluídas", format_integer(executed), "green"),
        ("Pendentes", format_integer(pending_os), "orange"),
        ("Improdutivas", format_integer(unproductive), "red"),
        ("Conclusão", format_percent(completion), "blue"),
        ("Quebra", format_percent(break_rate_value), "orange"),
        ("Técnicos na rota", format_integer(technicians), "navy"),
        ("Registros sem horário", format_integer(missing_time), "red"),
    ]
    rows = [cards[:4], cards[4:]]
    for row in rows:
        cols = st.columns(len(row))
        for col, (label, value, accent) in zip(cols, row):
            with col:
                render_totale_metric_card(label, value, accent=accent)

    if not orders.empty:
        status_counts = (
            orders["_ResultadoOSError"]
            .value_counts()
            .rename_axis("Status")
            .reset_index(name="O.S.")
        )
    else:
        status_counts = pd.DataFrame(columns=["Status", "O.S."])

    chart_col, alert_col = st.columns((1.2, 1))
    with chart_col:
        st.markdown("**Distribuição das O.S.**")
        if status_counts.empty:
            st.info("Sem O.S. para distribuir.")
        else:
            st.vega_lite_chart(
                status_counts,
                {
                    "mark": {"type": "bar", "cornerRadiusEnd": 6},
                    "encoding": {
                        "y": {"field": "Status", "type": "nominal", "sort": "-x", "title": None},
                        "x": {"field": "O.S.", "type": "quantitative", "title": "O.S."},
                        "color": {
                            "field": "Status",
                            "type": "nominal",
                            "scale": {
                                "domain": ["Executada", "Pendente", "Improdutiva"],
                                "range": ["#16A34A", "#F59E0B", "#EF4444"],
                            },
                            "legend": None,
                        },
                        "tooltip": [
                            {"field": "Status", "type": "nominal"},
                            {"field": "O.S.", "type": "quantitative"},
                        ],
                    },
                },
                use_container_width=True,
            )

    with alert_col:
        st.markdown("**Alertas rápidos**")
        no_resource = count_orders_without_value(activities, "Recurso") if "Recurso" in activities.columns else 0
        no_city = count_orders_without_value(activities, "Cidade") if "Cidade" in activities.columns else 0
        no_contract = count_orders_without_value(activities, "Contrato") if "Contrato" in activities.columns else 0
        alerts = pd.DataFrame(
            [
                {"Indicador": "OS sem técnico", "Valor": no_resource},
                {"Indicador": "OS sem cidade", "Valor": no_city},
                {"Indicador": "OS sem contrato", "Valor": no_contract},
                {"Indicador": "Registros sem horário", "Valor": missing_time},
                {"Indicador": "OS pendentes", "Valor": pending_os},
                {"Indicador": "OS improdutivas", "Valor": unproductive},
            ]
        )
        render_professional_dataframe(
            alerts,
            column_config={
                "Indicador": st.column_config.TextColumn("Indicador", width="large"),
                "Valor": st.column_config.NumberColumn("Valor", format="localized"),
            },
            alt="Alertas operacionais do dia",
        )

    st.markdown("**Pendências (prioridade operacional)**")
    if orders.empty:
        st.info("Sem ordens para listar.")
    else:
        pending = orders.loc[orders["_ResultadoOSError"].isin(["Pendente", "Improdutiva"])].copy()
        if pending.empty:
            st.success("Nenhuma pendência/improdutividade no recorte atual.")
        else:
            show_cols = [
                col
                for col in ["Data", "Cidade", "Recurso", "_EquipeMonitor", "Número da WO", "Status da Atividade", "Tipo de Atividade.1", "_MotivoQuebra", "_ResultadoOSError"]
                if col in pending.columns
            ]
            pending_view = pending[show_cols].rename(
                columns={
                    "Recurso": "Técnico",
                    "_EquipeMonitor": "Monitor",
                    "Número da WO": "WO",
                    "Tipo de Atividade.1": "Tipo",
                    "_MotivoQuebra": "Motivo/baixa",
                    "_ResultadoOSError": "Resultado",
                }
            )
            render_professional_dataframe(
                pending_view.head(200),
                height=360,
                alt="Lista de pendências e improdutivas do dia",
            )
            st.caption(f"Exibindo até 200 de {len(pending_view)} registros pendentes/improdutivos.")

    st.markdown("**Resumo por técnico (controle rápido)**")
    tech = _technician_goal_frame(activities, DEFAULT_DAILY_GOAL)
    if tech.empty:
        st.info("Sem dados por técnico.")
    else:
        control_cols = ["Técnico", "OS", "Concluída", "Pendente", "Em rota", "Improdutivas", "Conclusão", "Taxa de quebra"]
        control = tech[control_cols].sort_values(["Pendente", "Improdutivas", "OS"], ascending=[False, False, False])
        render_professional_dataframe(
            control,
            height=360,
            column_config={
                "Técnico": st.column_config.TextColumn("Técnico", width="large"),
                "OS": st.column_config.NumberColumn("OS", format="localized"),
                "Concluída": st.column_config.NumberColumn("Concluída", format="localized"),
                "Pendente": st.column_config.NumberColumn("Pendente", format="localized"),
                "Em rota": st.column_config.NumberColumn("Em rota", format="localized"),
                "Improdutivas": st.column_config.NumberColumn("Improdutivas", format="localized"),
                "Conclusão": st.column_config.ProgressColumn("Conclusão", min_value=0, max_value=1, format="percent"),
                "Taxa de quebra": st.column_config.ProgressColumn("Taxa de quebra", min_value=0, max_value=1, format="percent"),
            },
            alt="Resumo de controle por técnico",
        )


def render_produtividade_meta(activities: pd.DataFrame) -> None:
    st.subheader("Produtividade x meta por técnico")
    st.caption(
        f"Meta diária: {DEFAULT_DAILY_GOAL} O.S./técnico. Referência de média: {DEFAULT_AVERAGE_GOAL:.1f} O.S./técnico."
    )

    frame = _technician_goal_frame(activities, DEFAULT_DAILY_GOAL)
    if frame.empty:
        st.info("Sem dados de técnicos para avaliar meta.")
        return

    total_tech = len(frame)
    hit_goal = int((frame["OS"] >= DEFAULT_DAILY_GOAL).sum())
    hit_avg = int((frame["OS"] >= DEFAULT_AVERAGE_GOAL).sum())
    below_avg = int((frame["OS"] < DEFAULT_AVERAGE_GOAL).sum())
    avg_os = float(frame["OS"].mean()) if total_tech else 0.0
    avg_completion = float(frame["Conclusão"].mean()) if total_tech else 0.0

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    for col, label, value, accent in [
        (c1, "Técnicos", format_integer(total_tech), "navy"),
        (c2, "Média O.S./técnico", format_decimal(avg_os), "blue"),
        (c3, "Bateram meta (7)", format_integer(hit_goal), "green"),
        (c4, "Na média (5,3+)", format_integer(hit_avg), "blue"),
        (c5, "Abaixo da média", format_integer(below_avg), "orange"),
        (c6, "Conclusão média", format_percent(avg_completion), "green"),
    ]:
        with col:
            render_totale_metric_card(label, value, accent=accent)

    chart = frame[["Técnico", "OS", "% da meta"]].sort_values("OS", ascending=False).head(25).copy()
    st.markdown("**Ranking (top 25) vs meta**")
    st.vega_lite_chart(
        chart,
        {
            "layer": [
                {
                    "mark": {"type": "bar", "cornerRadiusEnd": 6},
                    "encoding": {
                        "y": {"field": "Técnico", "type": "nominal", "sort": "-x", "title": None},
                        "x": {"field": "OS", "type": "quantitative", "title": "O.S."},
                        "color": {
                            "condition": {"test": f"datum.OS >= {DEFAULT_DAILY_GOAL}", "value": "#16A34A"},
                            "value": "#F59E0B",
                        },
                        "tooltip": [
                            {"field": "Técnico", "type": "nominal"},
                            {"field": "OS", "type": "quantitative"},
                            {"field": "% da meta", "type": "quantitative", "format": ".0%"},
                        ],
                    },
                },
                {
                    "mark": {"type": "rule", "color": "#EF4444", "strokeDash": [6, 4], "size": 2},
                    "encoding": {"x": {"datum": DEFAULT_DAILY_GOAL}},
                },
            ]
        },
        use_container_width=True,
    )
    st.caption(f"Linha vermelha = meta ({DEFAULT_DAILY_GOAL} O.S.).")

    view = frame[
        [
            "Técnico",
            "OS",
            "Concluída",
            "Pendente",
            "Em rota",
            "Improdutivas",
            "Conclusão",
            "Taxa de quebra",
            "Tempo médio (min)",
            "Horas em atendimento",
            "% da meta",
            "Status da meta",
        ]
    ].sort_values(["OS", "Concluída"], ascending=[False, False])

    render_professional_dataframe(
        view,
        height=420,
        column_config={
            "Técnico": st.column_config.TextColumn("Técnico", width="large"),
            "OS": st.column_config.NumberColumn("OS", format="localized"),
            "Concluída": st.column_config.NumberColumn("Concluída", format="localized"),
            "Pendente": st.column_config.NumberColumn("Pendente", format="localized"),
            "Em rota": st.column_config.NumberColumn("Em rota", format="localized"),
            "Improdutivas": st.column_config.NumberColumn("Improdutivas", format="localized"),
            "Conclusão": st.column_config.ProgressColumn("Conclusão", min_value=0, max_value=1, format="percent"),
            "Taxa de quebra": st.column_config.ProgressColumn("Taxa de quebra", min_value=0, max_value=1, format="percent"),
            "Tempo médio (min)": st.column_config.NumberColumn("Tempo médio (min)", format="%.1f"),
            "Horas em atendimento": st.column_config.NumberColumn("Horas em atendimento", format="%.2f"),
            "% da meta": st.column_config.ProgressColumn("% da meta", min_value=0, max_value=1.5, format="percent"),
            "Status da meta": st.column_config.TextColumn("Status da meta"),
        },
        alt="Tabela de produtividade por técnico com meta",
    )


def _reincidence_frame(orders: pd.DataFrame, key_column: str, label: str) -> pd.DataFrame:
    if orders.empty or key_column not in orders.columns:
        return pd.DataFrame(columns=[label, "O.S.", "Improdutivas", "Taxa de quebra", "Técnicos", "Cidades", "Motivos", "Reincidente"])

    data = orders.copy()
    data[key_column] = clean_text(data[key_column])
    data = data.loc[is_present(data[key_column])].copy()
    if data.empty:
        return pd.DataFrame(columns=[label, "O.S.", "Improdutivas", "Taxa de quebra", "Técnicos", "Cidades", "Motivos", "Reincidente"])

    rows = []
    for key, group in data.groupby(key_column, sort=False):
        total = group["_DashboardWO"].nunique()
        improd = group.loc[group["_ResultadoOSError"] == "Improdutiva", "_DashboardWO"].nunique()
        techs = len(entity_set(group, "Recurso")) if "Recurso" in group.columns else 0
        cities = len(entity_set(group, "Cidade")) if "Cidade" in group.columns else 0
        motivos = ""
        if "_MotivoQuebra" in group.columns:
            motivo_counts = (
                group.loc[group["_ResultadoOSError"] == "Improdutiva", "_MotivoQuebra"]
                .astype("string")
                .str.strip()
            )
            motivo_counts = motivo_counts[is_present(motivo_counts)]
            if not motivo_counts.empty:
                top = motivo_counts.value_counts().head(2)
                motivos = " | ".join(f"{idx} ({val})" for idx, val in top.items())
        rows.append(
            {
                label: key,
                "O.S.": int(total),
                "Improdutivas": int(improd),
                "Taxa de quebra": _safe_pct(improd, total),
                "Técnicos": int(techs),
                "Cidades": int(cities),
                "Motivos": motivos,
                "Reincidente": bool(total > 1 or improd > 1),
            }
        )

    out = pd.DataFrame(rows)
    out = out.sort_values(["Improdutivas", "O.S.", label], ascending=[False, False, True]).reset_index(drop=True)
    return out


def render_reincidencia_quebras(activities: pd.DataFrame) -> None:
    st.subheader("Qualidade / reincidência de quebra")
    st.caption(
        "Identifica motivos recorrentes e reincidência por contrato/endereço para reduzir perda operacional."
    )

    orders = prepare_dashboard_orders(activities)
    if orders.empty:
        st.info("Sem O.S. para análise de qualidade.")
        return

    total = int(orders["_DashboardWO"].nunique())
    improd = int(orders.loc[orders["_ResultadoOSError"] == "Improdutiva", "_DashboardWO"].nunique())
    executed = int(orders.loc[orders["_ResultadoOSError"] == "Executada", "_DashboardWO"].nunique())
    break_rate_value = _safe_pct(improd, executed + improd)

    # reincidência base
    address_col = find_column(list(orders.columns), "Endereço")
    contract_col = "Contrato" if "Contrato" in orders.columns else find_column(list(orders.columns), "Contrato")
    if address_col:
        orders["_EnderecoChave"] = clean_text(orders[address_col]).astype("string")
        if "Cidade" in orders.columns:
            orders["_EnderecoChave"] = orders["_EnderecoChave"] + " | " + clean_text(orders["Cidade"]).astype("string")
    reinc_contract = _reincidence_frame(orders, contract_col, "Contrato") if contract_col else pd.DataFrame()
    reinc_address = _reincidence_frame(orders, "_EnderecoChave", "Endereço | Cidade") if address_col else pd.DataFrame()

    repeat_contracts = int(reinc_contract["Reincidente"].sum()) if not reinc_contract.empty else 0
    repeat_addresses = int(reinc_address["Reincidente"].sum()) if not reinc_address.empty else 0

    c1, c2, c3, c4, c5 = st.columns(5)
    for col, label, value, accent in [
        (c1, "O.S. analisadas", format_integer(total), "navy"),
        (c2, "O.S. improdutivas", format_integer(improd), "red"),
        (c3, "Taxa de quebra", format_percent(break_rate_value), "orange"),
        (c4, "Contratos reincidentes", format_integer(repeat_contracts), "orange"),
        (c5, "Endereços reincidentes", format_integer(repeat_addresses), "red"),
    ]:
        with col:
            render_totale_metric_card(label, value, accent=accent)

    reason = break_summary(orders, "_MotivoQuebra")
    if not reason.empty:
        reason = reason.rename(columns={"_MotivoQuebra": "Motivo de quebra"})
        st.markdown("**Pareto de motivos de quebra**")
        top_reason = reason.head(15)
        st.vega_lite_chart(
            top_reason,
            {
                "mark": {"type": "bar", "cornerRadiusEnd": 6},
                "encoding": {
                    "y": {"field": "Motivo de quebra", "type": "nominal", "sort": "-x", "title": None},
                    "x": {"field": "O.S. improdutivas", "type": "quantitative", "title": "O.S. improdutivas"},
                    "color": {"value": "#EF4444"},
                    "tooltip": [
                        {"field": "Motivo de quebra", "type": "nominal"},
                        {"field": "O.S. improdutivas", "type": "quantitative"},
                        {"field": "O.S. executadas", "type": "quantitative"},
                        {"field": "Taxa de quebra", "type": "quantitative", "format": ".1%"},
                    ],
                },
            },
            use_container_width=True,
        )
        render_professional_dataframe(
            reason.head(30),
            height=320,
            column_config={
                "Motivo de quebra": st.column_config.TextColumn("Motivo de quebra", width="large"),
                "O.S. improdutivas": st.column_config.NumberColumn("O.S. improdutivas", format="localized"),
                "O.S. executadas": st.column_config.NumberColumn("O.S. executadas", format="localized"),
                "O.S. avaliadas": st.column_config.NumberColumn("O.S. avaliadas", format="localized"),
                "Taxa de quebra": st.column_config.ProgressColumn("Taxa de quebra", min_value=0, max_value=1, format="percent"),
            },
            alt="Motivos de quebra",
        )
    else:
        st.info("Sem motivos de quebra no recorte.")

    reincidence_view = st.selectbox(
        "Tipo de reincidência",
        ["Por contrato", "Por endereço"],
        key="break_reincidence_view",
    )
    if reincidence_view == "Por contrato":
        if reinc_contract.empty:
            st.info("Sem coluna de contrato ou sem dados para reincidência por contrato.")
        else:
            view = reinc_contract.loc[reinc_contract["Reincidente"]].copy()
            if view.empty:
                st.success("Nenhuma reincidência por contrato no recorte.")
            else:
                render_professional_dataframe(
                    view.head(100),
                    height=340,
                    column_config={
                        "Contrato": st.column_config.TextColumn("Contrato", width="medium"),
                        "O.S.": st.column_config.NumberColumn("O.S.", format="localized"),
                        "Improdutivas": st.column_config.NumberColumn("Improdutivas", format="localized"),
                        "Taxa de quebra": st.column_config.ProgressColumn("Taxa de quebra", min_value=0, max_value=1, format="percent"),
                        "Técnicos": st.column_config.NumberColumn("Técnicos", format="localized"),
                        "Cidades": st.column_config.NumberColumn("Cidades", format="localized"),
                        "Motivos": st.column_config.TextColumn("Motivos", width="large"),
                        "Reincidente": st.column_config.CheckboxColumn("Reincidente"),
                    },
                    alt="Reincidência por contrato",
                )
    else:
        if reinc_address.empty:
            st.info("Sem endereço/cidade para reincidência.")
        else:
            view = reinc_address.loc[reinc_address["Reincidente"]].copy()
            if view.empty:
                st.success("Nenhuma reincidência por endereço no recorte.")
            else:
                render_professional_dataframe(
                    view.head(100),
                    height=340,
                    column_config={
                        "Endereço | Cidade": st.column_config.TextColumn("Endereço | Cidade", width="large"),
                        "O.S.": st.column_config.NumberColumn("O.S.", format="localized"),
                        "Improdutivas": st.column_config.NumberColumn("Improdutivas", format="localized"),
                        "Taxa de quebra": st.column_config.ProgressColumn("Taxa de quebra", min_value=0, max_value=1, format="percent"),
                        "Técnicos": st.column_config.NumberColumn("Técnicos", format="localized"),
                        "Cidades": st.column_config.NumberColumn("Cidades", format="localized"),
                        "Motivos": st.column_config.TextColumn("Motivos", width="large"),
                        "Reincidente": st.column_config.CheckboxColumn("Reincidente"),
                    },
                    alt="Reincidência por endereço",
                )


def render_capacidade_demanda(activities: pd.DataFrame) -> None:
    st.subheader("Capacidade x demanda")
    st.caption(
        f"Compara demanda (O.S. do recorte) com capacidade projetada ({DEFAULT_DAILY_GOAL} O.S. por técnico ATIVO)."
    )

    assets = load_asset_snapshot()
    demand = count_orders(activities)

    if assets is None or assets.empty:
        st.warning("Lista de ativos indisponível; exibindo apenas demanda.")
        render_totale_metric_card("Demanda (O.S.)", format_integer(demand), accent="navy")
        return

    assets_work = assets.copy()
    if "Situação" in assets_work.columns:
        assets_work["Situação"] = clean_text(assets_work["Situação"])
    else:
        assets_work["Situação"] = pd.Series("", index=assets_work.index, dtype="string")
    active = assets_work.loc[assets_work["Situação"].str.casefold() == "ativo"].copy()

    if "Técnico" in active.columns:
        active_techs = int(clean_text(active["Técnico"])[is_present(clean_text(active["Técnico"]))].nunique())
    else:
        active_techs = len(active)

    capacity = active_techs * DEFAULT_DAILY_GOAL
    gap = demand - capacity
    coverage = _safe_pct(capacity, demand) if demand else 0.0

    c1, c2, c3, c4, c5 = st.columns(5)
    for col, label, value, accent in [
        (c1, "Demanda (O.S.)", format_integer(demand), "navy"),
        (c2, "Técnicos ativos", format_integer(active_techs), "blue"),
        (c3, "Capacidade (7/técnico)", format_integer(capacity), "green"),
        (c4, "Gap (demanda-capacidade)", format_integer(gap), "orange" if gap > 0 else "green"),
        (c5, "Cobertura da capacidade", format_percent(coverage), "green" if coverage >= 1 else "orange"),
    ]:
        with col:
            render_totale_metric_card(label, value, accent=accent)

    # detalhamento por Monitor/Base
    dim_col = "Monitor" if "Monitor" in active.columns else ("Base" if "Base" in active.columns else None)
    if not dim_col:
        st.info("A lista de ativos não possui coluna de Monitor/Base para detalhamento.")
        return

    cap = active.copy()
    cap[dim_col] = clean_text(cap[dim_col]).replace("", "Não informado")
    if "Técnico" in cap.columns:
        cap["_tec"] = clean_text(cap["Técnico"])
    else:
        cap["_tec"] = cap.index.astype("string")
    cap = (
        cap.groupby(dim_col, dropna=False)["_tec"]
        .nunique()
        .reset_index(name="Técnicos ativos")
    )
    cap["Capacidade"] = cap["Técnicos ativos"].astype(int) * DEFAULT_DAILY_GOAL

    demand_dim = "_EquipeMonitor" if dim_col == "Monitor" else "_EquipeBase"
    dem = pd.DataFrame(columns=[dim_col, "Demanda (O.S.)"])
    if demand_dim in activities.columns and "Número da WO" in activities.columns:
        tmp = activities[[demand_dim, "Número da WO"]].copy()
        tmp[demand_dim] = clean_text(tmp[demand_dim]).replace("", "Não informado")
        tmp["_wo"] = clean_text(tmp["Número da WO"])
        tmp = tmp.loc[is_present(tmp["_wo"])].copy()
        dem = (
            tmp.groupby(demand_dim)["_wo"]
            .nunique()
            .reset_index(name="Demanda (O.S.)")
            .rename(columns={demand_dim: dim_col})
        )

    merged = cap.merge(dem, on=dim_col, how="outer")
    merged["Técnicos ativos"] = pd.to_numeric(merged["Técnicos ativos"], errors="coerce").fillna(0).astype(int)
    merged["Capacidade"] = pd.to_numeric(merged["Capacidade"], errors="coerce").fillna(0).astype(int)
    merged["Demanda (O.S.)"] = pd.to_numeric(merged["Demanda (O.S.)"], errors="coerce").fillna(0).astype(int)
    merged["Gap"] = merged["Demanda (O.S.)"] - merged["Capacidade"]
    merged["Cobertura"] = merged.apply(
        lambda r: _safe_pct(r["Capacidade"], r["Demanda (O.S.)"]) if r["Demanda (O.S.)"] else (1.0 if r["Capacidade"] > 0 else 0.0),
        axis=1,
    )
    merged = merged.sort_values(["Gap", "Demanda (O.S.)"], ascending=[False, False]).reset_index(drop=True)

    st.markdown(f"**Capacidade x demanda por {dim_col.lower()}**")
    chart_df = merged[[dim_col, "Demanda (O.S.)", "Capacidade"]].melt(
        id_vars=[dim_col], var_name="Tipo", value_name="Valor"
    )
    st.vega_lite_chart(
        chart_df,
        {
            "mark": {"type": "bar", "cornerRadiusEnd": 4},
            "encoding": {
                "y": {"field": dim_col, "type": "nominal", "sort": "-x", "title": None},
                "x": {"field": "Valor", "type": "quantitative", "title": "O.S."},
                "color": {
                    "field": "Tipo",
                    "type": "nominal",
                    "scale": {
                        "domain": ["Demanda (O.S.)", "Capacidade"],
                        "range": ["#1D4ED8", "#16A34A"],
                    },
                },
                "tooltip": [
                    {"field": dim_col, "type": "nominal"},
                    {"field": "Tipo", "type": "nominal"},
                    {"field": "Valor", "type": "quantitative"},
                ],
            },
        },
        use_container_width=True,
    )

    render_professional_dataframe(
        merged,
        height=380,
        column_config={
            dim_col: st.column_config.TextColumn(dim_col, width="large"),
            "Técnicos ativos": st.column_config.NumberColumn("Técnicos ativos", format="localized"),
            "Demanda (O.S.)": st.column_config.NumberColumn("Demanda (O.S.)", format="localized"),
            "Capacidade": st.column_config.NumberColumn("Capacidade", format="localized"),
            "Gap": st.column_config.NumberColumn("Gap", format="localized"),
            "Cobertura": st.column_config.ProgressColumn("Cobertura", min_value=0, max_value=1.5, format="percent"),
        },
        alt=f"Capacidade x demanda por {dim_col.lower()}",
    )


def render_activity_list(
    activities: pd.DataFrame,
    show_date: bool,
    contract_column: str | None,
    baixa_column: str | None,
) -> None:
    st.subheader("Lista de atividades")
    table_columns = [
        "Recurso",
        "Status da Atividade",
        "Tipo de Atividade.1",
        "Cidade",
        "Data",
        "Número da WO",
        "Início",
        "Fim",
        "Endereço",
    ]
    if contract_column:
        table_columns.append(contract_column)
    if baixa_column:
        table_columns.extend(["_Baixa", "_StatusBaixa"])
    table_labels = {
        "Recurso": "Técnico",
        "Status da Atividade": "Status",
        "Tipo de Atividade.1": "Tipo de atividade",
        "Número da WO": "Número da O.S.",
        "_Baixa": "Código / descrição da baixa",
        "_StatusBaixa": "Situação da baixa",
    }
    if contract_column:
        table_labels[contract_column] = "Contrato"
    activity_table = activities[table_columns].rename(columns=table_labels)
    display_table = activity_table.assign(
        Início=normalize_time(activities["Início"]),
        Fim=normalize_time(activities["Fim"]),
    )

    # A data de uma base diária é a mesma em todas as linhas e já aparece na
    # legenda do arquivo; a coluna só é exibida quando há mais de uma data.
    displayed_table = (
        display_table if show_date else display_table.drop(columns=["Data"])
    )
    render_professional_dataframe(
        displayed_table,
        height=520,
        column_config=activity_column_config(show_date, contract_column, baixa_column),
        alt="Atividades filtradas com técnico, status, endereço e horários",
    )
    st.download_button(
        "Baixar atividades filtradas",
        data=activity_table.to_csv(index=False).encode("utf-8-sig"),
        file_name="atividades_abcdm_filtradas.csv",
        mime="text/csv",
        icon=":material/download:",
    )


def render_totale_metric_card(
    label: str,
    value: str | int,
    accent: str = "navy",
    caption: str | None = None,
) -> None:
    """Renderiza um card de KPI personalizado com a identidade visual TOTALE."""
    accent = accent if accent in {"navy", "orange", "green", "blue", "red"} else "navy"
    caption_html = (
        f'<div class="totale-kpi-caption">{escape(caption)}</div>'
        if caption
        else ""
    )
    st.markdown(
        f"""
        <article class="totale-kpi-card totale-kpi-card-accent-{accent}">
          <div class="totale-kpi-label">{escape(label)}</div>
          <div class="totale-kpi-value">{escape(str(value))}</div>
          {caption_html}
        </article>
        """,
        unsafe_allow_html=True,
    )


def render_totale_break_card(
    title: str,
    break_rate: float,
    unproductive_orders: int,
    total_orders: int,
    accent: str,
) -> None:
    """Renderiza um cartão compacto para a taxa de quebra por categoria."""
    accent = accent if accent in {"navy", "orange", "blue"} else "navy"
    percentage = min(max(break_rate * 100, 0.0), 100.0)
    percentage_text = f"{percentage:.1f}%".replace(".", ",")
    st.markdown(
        f"""
        <article class="totale-break-card totale-break-card-accent-{accent}"
                 aria-label="{escape(title)}: {escape(percentage_text)} de quebra">
          <div class="totale-break-card-heading">
            <div class="totale-break-card-title">{escape(title)}</div>
            <span class="totale-break-card-tag">QUEBRA</span>
          </div>
          <div class="totale-break-card-value">{escape(percentage_text)}</div>
          <div class="totale-break-card-track" role="progressbar"
               aria-label="Taxa de quebra" aria-valuemin="0" aria-valuemax="100"
               aria-valuenow="{percentage:.1f}">
            <span style="width: {percentage:.1f}%"></span>
          </div>
          <div class="totale-break-card-caption">
            <strong>{unproductive_orders}</strong> improdutivas
            <span aria-hidden="true">·</span>
            <strong>{total_orders}</strong> O.S. na categoria
          </div>
        </article>
        """,
        unsafe_allow_html=True,
    )


def aplicar_estilo_totale(font_theme_name: str) -> None:
    """Aplica identidade TOTALE e a combinação tipográfica escolhida."""
    font_theme = PORTAL_FONT_THEMES.get(
        font_theme_name, PORTAL_FONT_THEMES["Moderna e Executiva"]
    )
    st.markdown(
        f"""
        <style>
        @import url("https://fonts.googleapis.com/css2?family={font_theme['google_fonts']}&display=swap");
        :root {{
            --portal-heading-font: "{font_theme['heading']}";
            --portal-body-font: "{font_theme['body']}";
            --portal-mono-font: "{font_theme['mono']}";
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )
    st.markdown(
        """
        <style>
        :root {
            --totale-navy: #012869;
            --totale-orange: #F37C04;
            --totale-green: #047857;
            --totale-red: #B91C1C;
            --totale-ink: #122033;
            --totale-muted: #64748B;
            --totale-border: #E6EDF5;
            --totale-surface: #FFFFFF;
            --totale-page: #F3F6FB;
        }
        [data-testid="stAppViewContainer"] {
            background: radial-gradient(circle at 96% 4%, rgba(10,72,170,.09), transparent 27%), var(--totale-page);
            font-family: var(--portal-body-font), sans-serif;
            font-size: 17px;
        }
        [data-testid="stSidebar"], [data-testid="stWidgetLabel"], button, input, textarea, select {
            font-family: var(--portal-body-font), sans-serif;
        }
        h1, h2, h3, h4, h5, h6 { font-family: var(--portal-heading-font), sans-serif; }
        [data-testid="stMetricValue"], .totale-kpi-value, .vol-kpi-value, .vol-tile-value,
        code, pre, kbd { font-family: var(--portal-mono-font), monospace; font-variant-numeric: tabular-nums; }
        [data-testid="stDataFrame"], [data-testid="stTable"] { font-family: var(--portal-body-font), sans-serif; }
        [data-testid="stMarkdownContainer"] p, [data-testid="stCaptionContainer"] { font-size: 1.02rem; }
        [data-testid="stMainBlockContainer"] {
            padding-top: 1.35rem;
            padding-bottom: 2rem;
            max-width: 1560px;
        }
        h1, h2, h3 { color: var(--totale-navy); }
        h1 {
            position: relative;
            padding-bottom: .48rem;
            margin-bottom: .7rem;
        }
        h1::after {
            content: "";
            position: absolute;
            left: 0;
            bottom: 0;
            width: 72px;
            height: 4px;
            border-radius: 999px;
            background: linear-gradient(90deg, var(--totale-orange), #FBBF24);
        }
        h2 { margin-top: 1rem; }
        [data-testid="stMetric"] {
            background: var(--totale-surface);
            border: 1px solid var(--totale-border);
            border-left: 4px solid var(--totale-orange);
            border-radius: 12px;
            padding: 13px 16px;
            box-shadow: 0 2px 8px rgba(1, 40, 105, .045);
        }
        [data-testid="stMetricLabel"] { color: var(--totale-muted); }
        [data-testid="stMetricValue"] {
            color: var(--totale-ink);
            font-variant-numeric: tabular-nums;
        }
        h1, h2, h3 { letter-spacing: -.025em; }
        [data-testid="stTabs"] [role="tablist"] { gap: .15rem; overflow-x: auto; }
        [data-testid="stTabs"] button[role="tab"] { color: var(--totale-muted); font-weight: 650; white-space: nowrap; }
        [data-testid="stTabs"] button[role="tab"][aria-selected="true"] { color: var(--totale-navy); }
        [data-testid="stTabs"] button[role="tab"][aria-selected="true"]::after { background: var(--totale-orange); }
        [data-testid="stDownloadButton"] button, [data-testid="stFormSubmitButton"] button {
            border-color: var(--totale-orange);
            color: var(--totale-navy);
            font-weight: 650;
        }
        [data-testid="stDownloadButton"] button:hover { border-color: var(--totale-navy); color: var(--totale-navy); background: #FFF7ED; }
        [data-testid="stBaseButton-primary"] {
            border: 1px solid var(--totale-navy);
            border-radius: 10px;
            background: linear-gradient(110deg, #0A48AA, #012869);
            box-shadow: 0 4px 12px rgba(1, 40, 105, .18);
            font-weight: 700;
            transition: transform .15s ease, box-shadow .15s ease, background .15s ease;
        }
        [data-testid="stBaseButton-primary"]:hover {
            background: linear-gradient(110deg, #F37C04, #D95F00);
            border-color: #D95F00;
            transform: translateY(-1px);
            box-shadow: 0 6px 16px rgba(217, 95, 0, .2);
        }
        [data-testid="stDataFrame"] { box-shadow: 0 6px 18px rgba(1, 40, 105, .06); }
        [data-testid="stExpander"] { border-radius: 12px; border-color: var(--totale-border); }
        [data-testid="stSidebar"] {
            background: var(--totale-navy);
            border-right: 1px solid rgba(255,255,255,.12);
        }
        [data-testid="stSidebar"] > div:first-child {
            padding-top: 1.15rem;
        }
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"],
        [data-testid="stSidebar"] [data-testid="stWidgetLabel"] {
            color: #FFFFFF;
        }
        [data-testid="stSidebar"] [data-testid="stRadio"] label {
            color: #FFFFFF;
        }
        [data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] {
            gap: 5px;
        }
        [data-testid="stSidebar"] [data-testid="stRadio"] [role="radio"] {
            border-radius: 9px;
            padding: 7px 9px;
        }
        [data-testid="stSidebar"] [data-testid="stRadio"] [role="radio"]:hover {
            background: rgba(255,255,255,.08);
        }
        [data-testid="stSidebar"] [data-testid="stRadio"] [data-checked="true"] {
            background: rgba(243,124,4,.18);
        }
        [data-testid="stSidebar"] [data-testid="stTextInput"] input,
        [data-testid="stSidebar"] [data-testid="stMultiSelect"] > div,
        [data-testid="stSidebar"] [data-testid="stSelectbox"] > div,
        [data-testid="stSidebar"] [data-testid="stNumberInput"] > div {
            border-radius: 9px;
        }
        [data-testid="stSidebar"] [data-testid="stCaptionContainer"] {
            color: #CBD5E1;
        }
        [data-testid="stDataFrame"] {
            border: 1px solid var(--totale-border);
            border-radius: 10px;
            overflow: hidden;
        }
        [data-testid="stProgress"] > div > div > div {
            background-color: var(--totale-green);
        }
        .totale-overview-bar {
            display: flex;
            align-items: center;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 12px;
            margin: 4px 0 16px;
            padding: 13px 16px;
            border: 1px solid #0A48AA;
            border-radius: 12px;
            background: linear-gradient(105deg, #012869 0%, #0A48AA 100%);
            color: #FFFFFF;
        }
        .totale-area-summary {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 16px;
            margin: 4px 0 16px;
            padding: 11px 18px;
            border: 1px solid var(--totale-border);
            border-radius: 12px;
            background: #FFFFFF;
            color: var(--totale-ink);
        }
        .totale-area-label { color: #475569; font-size: 1rem; }
        .totale-area-summary strong { font-size: 1.8rem; line-height: 1; }
        .totale-overview-title {
            display: flex;
            align-items: center;
            gap: 10px;
            font-size: 1.04rem;
            font-weight: 750;
            letter-spacing: -.01em;
        }
        .totale-overview-icon { color: #FDBA74; font-size: 1.2rem; }
        .totale-overview-chips { display: flex; flex-wrap: wrap; gap: 8px; }
        .totale-chip {
            display: inline-flex;
            align-items: center;
            border: 1px solid rgba(255,255,255,.72);
            border-radius: 999px;
            background: #FFFFFF;
            color: var(--totale-navy);
            padding: 4px 10px;
            font-size: .85rem;
            font-weight: 700;
            white-space: nowrap;
        }
        .totale-chip-accent { color: #C2410C; }
        .totale-kpi-card {
            position: relative;
            min-height: 118px;
            height: 100%;
            padding: 16px 18px 14px;
            border: 1px solid var(--totale-border);
            border-radius: 14px;
            background: linear-gradient(145deg, #FFFFFF 0%, #F8FAFD 100%);
            box-shadow: 0 8px 22px rgba(1, 40, 105, .07);
            overflow: hidden;
        }
        .totale-kpi-card::before {
            content: "";
            position: absolute;
            inset: 0 auto 0 0;
            width: 5px;
            background: var(--totale-accent, var(--totale-navy));
        }
        .totale-kpi-card::after {
            content: "";
            position: absolute;
            width: 74px;
            height: 74px;
            right: -34px;
            top: -38px;
            border-radius: 999px;
            background: var(--totale-accent-soft, rgba(10,72,170,.10));
        }
        .totale-kpi-label {
            min-height: 38px;
            color: var(--totale-muted);
            font-size: .9rem;
            line-height: 1.25;
            font-weight: 750;
            letter-spacing: .045em;
            text-transform: uppercase;
        }
        .totale-kpi-value {
            color: var(--totale-ink);
            font-size: clamp(1.65rem, 2.2vw, 2.15rem);
            line-height: 1;
            font-weight: 800;
            font-variant-numeric: tabular-nums;
        }
        .totale-kpi-caption {
            margin-top: 8px;
            color: var(--totale-muted);
            font-size: .88rem;
            line-height: 1.25;
        }
        .totale-kpi-card-accent-navy { --totale-accent: #012869; --totale-accent-soft: rgba(1,40,105,.12); }
        .totale-kpi-card-accent-orange { --totale-accent: #F37C04; --totale-accent-soft: rgba(243,124,4,.16); }
        .totale-kpi-card-accent-green { --totale-accent: #047857; --totale-accent-soft: rgba(4,120,87,.14); }
        .totale-kpi-card-accent-blue { --totale-accent: #0A48AA; --totale-accent-soft: rgba(10,72,170,.14); }
        .totale-kpi-card-accent-red { --totale-accent: #B91C1C; --totale-accent-soft: rgba(185,28,28,.12); }
        .totale-break-card {
            position: relative;
            height: 100%;
            min-height: 156px;
            padding: 17px 18px 15px;
            overflow: hidden;
            border: 1px solid var(--totale-border);
            border-radius: 14px;
            background: linear-gradient(145deg, #FFFFFF 0%, #F8FAFD 100%);
            box-shadow: 0 7px 20px rgba(1, 40, 105, .065);
        }
        .totale-break-card::before {
            content: "";
            position: absolute;
            inset: 0 0 auto;
            height: 4px;
            background: var(--break-accent);
        }
        .totale-break-card-accent-orange { --break-accent: #F37C04; --break-soft: rgba(243,124,4,.12); }
        .totale-break-card-accent-navy { --break-accent: #012869; --break-soft: rgba(1,40,105,.09); }
        .totale-break-card-accent-blue { --break-accent: #0A48AA; --break-soft: rgba(10,72,170,.10); }
        .totale-break-card-heading {
            display: flex;
            align-items: flex-start;
            justify-content: space-between;
            gap: 10px;
        }
        .totale-break-card-title {
            color: var(--totale-navy);
            font-size: .92rem;
            line-height: 1.3;
            font-weight: 700;
        }
        .totale-break-card-tag {
            flex: 0 0 auto;
            padding: 4px 8px;
            border-radius: 999px;
            background: var(--break-soft);
            color: var(--break-accent);
            font-size: .74rem;
            line-height: 1.2;
            font-weight: 800;
            letter-spacing: .055em;
        }
        .totale-break-card-value {
            margin: 14px 0 11px;
            color: var(--totale-ink);
            font-size: clamp(1.8rem, 2.6vw, 2.35rem);
            line-height: 1;
            font-weight: 800;
            font-variant-numeric: tabular-nums;
        }
        .totale-break-card-track {
            height: 5px;
            overflow: hidden;
            border-radius: 999px;
            background: #E8EEF6;
        }
        .totale-break-card-track span {
            display: block;
            height: 100%;
            border-radius: inherit;
            background: var(--break-accent);
        }
        .totale-break-card-caption {
            display: flex;
            align-items: baseline;
            flex-wrap: wrap;
            gap: 4px;
            margin-top: 12px;
            color: var(--totale-muted);
            font-size: .88rem;
            line-height: 1.35;
        }
        .totale-break-card-caption strong {
            color: var(--totale-navy);
            font-weight: 750;
        }
        .vol-banner {
            background: linear-gradient(135deg, #0B4DAF 0%, #012869 62%, #001B45 100%);
            border-radius: 16px;
            padding: 14px 22px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 10px;
            color: #FFFFFF;
            box-shadow: 0 14px 30px rgba(2, 20, 60, .22);
        }
        .vol-banner-label {
            display: flex;
            align-items: center;
            flex-wrap: wrap;
            gap: 12px;
            font-size: .9rem;
            letter-spacing: .12em;
            font-weight: 800;
            color: #BFDBFE;
            text-transform: uppercase;
        }
        .vol-banner-badge {
            background: #FFFFFF;
            color: #012869;
            border-radius: 999px;
            padding: 6px 20px;
            font-weight: 800;
            font-size: .88rem;
            letter-spacing: .1em;
        }
        .vol-banner-meta { color: #DBEAFE; font-weight: 600; font-size: .9rem; }
        .vol-section {
            display: flex;
            align-items: center;
            flex-wrap: wrap;
            gap: 12px;
            margin: 20px 0 0;
        }
        .vol-section-title {
            display: flex;
            align-items: center;
            gap: 10px;
            color: #0F2747;
            font-size: 1.28rem;
            font-weight: 800;
        }
        .vol-badge {
            border-radius: 999px;
            padding: 4px 14px;
            font-size: .76rem;
            font-weight: 800;
            letter-spacing: .14em;
        }
        .vol-badge-blue { background: #DBEAFE; color: #1D4ED8; }
        .vol-badge-amber { background: #FEF3C7; color: #B45309; }
        .vol-caption { margin: 4px 0 10px; color: var(--totale-muted); font-size: .92rem; }
        .vol-kpi {
            position: relative;
            overflow: hidden;
            border-radius: 16px;
            padding: 15px 18px 13px;
            color: #FFFFFF;
            box-shadow: 0 12px 26px rgba(2, 20, 60, .18);
        }
        .vol-kpi::before {
            content: "";
            position: absolute;
            top: 0; left: 0; right: 0;
            height: 3px;
            background: var(--vol-edge, #FFFFFF);
            opacity: .9;
        }
        .vol-kpi-label {
            font-size: .84rem;
            font-weight: 800;
            letter-spacing: .13em;
            text-transform: uppercase;
            color: rgba(255, 255, 255, .8);
        }
        .vol-kpi-value {
            margin-top: 7px;
            font-size: clamp(1.7rem, 2.4vw, 2.15rem);
            line-height: 1.05;
            font-weight: 800;
            font-variant-numeric: tabular-nums;
        }
        .vol-kpi-caption { margin-top: 6px; font-size: .9rem; color: rgba(255, 255, 255, .75); }
        .vol-kpi-navy { background: linear-gradient(140deg, #0A48AA 0%, #012869 78%); --vol-edge: #60A5FA; }
        .vol-kpi-green { background: linear-gradient(140deg, #0E9F6E 0%, #046C4E 80%); --vol-edge: #6EE7B7; }
        .vol-kpi-slate { background: linear-gradient(140deg, #334155 0%, #0F172A 82%); --vol-edge: #94A3B8; }
        .vol-kpi-orange { background: linear-gradient(140deg, #C2410C 0%, #7C2D12 82%); --vol-edge: #FDBA74; }
        .vol-kpi-red { background: linear-gradient(140deg, #DC2626 0%, #7F1D1D 82%); --vol-edge: #FCA5A5; }
        .vol-kpi-blue { background: linear-gradient(140deg, #2563EB 0%, #1E3A8A 82%); --vol-edge: #93C5FD; }
        .vol-panel {
            background: #FFFFFF;
            border: 1px solid var(--totale-border);
            border-radius: 18px;
            overflow: hidden;
            box-shadow: 0 14px 30px rgba(2, 20, 60, .13);
        }
        .vol-panel-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 12px;
            padding: 15px 20px;
            color: #FFFFFF;
        }
        .vol-panel-header-green { background: linear-gradient(135deg, #0E9F6E 0%, #046C4E 85%); }
        .vol-panel-header-orange { background: linear-gradient(135deg, #D97706 0%, #92400E 85%); }
        .vol-panel-identity { display: flex; align-items: center; gap: 12px; }
        .vol-panel-dot {
            width: 36px; height: 36px;
            border-radius: 12px;
            background: rgba(255, 255, 255, .18);
            display: flex; align-items: center; justify-content: center;
        }
        .vol-panel-dot span { width: 14px; height: 14px; border-radius: 50%; display: block; }
        .vol-panel-tag { font-size: .76rem; letter-spacing: .16em; font-weight: 800; opacity: .85; }
        .vol-panel-title { margin-top: 3px; font-size: 1.12rem; font-weight: 800; }
        .vol-panel-count { text-align: right; line-height: 1; }
        .vol-panel-count-value { font-size: 2.5rem; font-weight: 800; font-variant-numeric: tabular-nums; }
        .vol-panel-count-label { margin-top: 4px; font-size: .74rem; letter-spacing: .14em; font-weight: 700; opacity: .85; }
        .vol-panel-body {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 10px;
            padding: 13px;
            background: #F8FAFF;
        }
        .vol-tile {
            background: #FFFFFF;
            border: 1px solid var(--totale-border);
            border-radius: 12px;
            padding: 10px 10px 9px;
            text-align: center;
        }
        .vol-tile-label {
            font-size: .72rem;
            font-weight: 800;
            letter-spacing: .09em;
            color: var(--totale-muted);
            text-transform: uppercase;
        }
        .vol-tile-value {
            margin-top: 4px;
            font-size: 1.22rem;
            font-weight: 800;
            color: #0F2747;
            font-variant-numeric: tabular-nums;
        }
        .vol-tile-value-green { color: #047857; }
        .vol-tile-value-orange { color: #C2410C; }
        .vol-tile-caption { margin-top: 3px; font-size: .82rem; color: #94A3B8; }
        .vol-panel-foot {
            display: flex;
            align-items: center;
            gap: 12px;
            padding: 11px 16px 14px;
            background: #FFFFFF;
            border-top: 1px solid #F1F5F9;
        }
        .vol-foot-status { display: flex; align-items: center; gap: 6px; font-size: .86rem; font-weight: 800; white-space: nowrap; }
        .vol-foot-status-amber { color: #B45309; }
        .vol-foot-status-green { color: #047857; }
        .vol-foot-track { flex: 1; height: 8px; border-radius: 999px; background: #E2E8F0; overflow: hidden; }
        .vol-foot-track span { display: block; height: 100%; border-radius: inherit; }
        .vol-foot-gap { font-size: .9rem; color: var(--totale-muted); white-space: nowrap; }
        .vol-diff {
            display: flex;
            align-items: center;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 10px 18px;
            margin-top: 12px;
            padding: 13px 20px;
            background: #FFFFFF;
            border: 1px solid var(--totale-border);
            border-radius: 14px;
        }
        .vol-diff-group { display: flex; align-items: baseline; flex-wrap: wrap; gap: 10px; }
        .vol-diff-label { font-size: .8rem; font-weight: 800; letter-spacing: .14em; color: var(--totale-muted); }
        .vol-diff-value { font-size: 1.08rem; font-weight: 800; color: #0F2747; }
        .vol-diff-note { font-size: .86rem; color: var(--totale-muted); }
        .vol-table-banner {
            display: flex;
            align-items: center;
            gap: 10px;
            margin-bottom: 10px;
            padding: 12px 18px;
            border-radius: 14px;
            color: #FFFFFF;
            background: linear-gradient(135deg, #0B4DAF 0%, #012869 66%, #001B45 100%);
            font-size: .95rem;
            font-weight: 800;
            letter-spacing: .07em;
            box-shadow: 0 10px 24px rgba(2, 20, 60, .18);
        }
        @media (max-width: 700px) {
            .vol-panel-body { grid-template-columns: repeat(2, minmax(0, 1fr)); }
            [data-testid="stMainBlockContainer"] { padding: .8rem .75rem 1.5rem; }
            .totale-overview-bar { align-items: flex-start; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_totale_overview_bar(
    technicians: int,
    projected_average: float,
    break_percent: float,
    area_count: int,
    area_label: str,
) -> None:
    """Faixa executiva inspirada no cabeçalho de visão geral do Painel TOTALE."""
    average_text = f"{projected_average:.1f}".replace(".", ",")
    break_text = f"{break_percent:.1%}".replace(".", ",")
    st.markdown(
        f"""
        <section class="totale-overview-bar" aria-label="Visão geral da rota">
          <div class="totale-overview-title">
            <span class="totale-overview-icon" aria-hidden="true">◉</span>
            <span>Visão geral</span>
          </div>
          <div class="totale-overview-chips">
            <span class="totale-chip">{technicians} técnicos</span>
            <span class="totale-chip totale-chip-accent">prévia média O.S./técnico {average_text}</span>
            <span class="totale-chip totale-chip-accent">quebra {break_text}</span>
            <span class="totale-chip">{area_count} {area_label}</span>
          </div>
        </section>
        """,
        unsafe_allow_html=True,
    )


def main() -> None:
    st.set_page_config(
        page_title="Painel ABCDM",
        page_icon=":material/assignment:",
        layout="wide",
    )
    with st.sidebar:
        st.header("Painel ABCDM", icon=":material/dashboard:")
        st.caption("Navegação operacional")
        font_theme_name = st.selectbox(
            "Tipografia do portal",
            list(PORTAL_FONT_THEMES),
            index=0,
            key="portal_font_theme",
            help="Aplica a combinação escolhida a títulos, textos, tabelas e indicadores numéricos.",
        )

    aplicar_estilo_totale(font_theme_name)

    selected_page = st.sidebar.radio(
        "Navegação",
        [
            "Atividades",
            "Produção do dia",
            "Diário de Bordo",
        ],
        horizontal=False,
        format_func=lambda page: {
            "Atividades": ":material/assignment: Atividades",
            "Produção do dia": ":material/monitoring: Produção do dia",
            "Diário de Bordo": ":material/event_note: Diário de Bordo",
        }[page],
        captions=[
            "Ordens de serviço e quebra geral",
            "Rota, projeção e volumetria",
            "Status diário da equipe",
        ],
        label_visibility="collapsed",
    )

    if selected_page == "Diário de Bordo":
        run_path(str(Path(__file__).with_name("diario_bordo.py")), run_name="diario_bordo")
        return

    uploaded_file = render_upload_sidebar()

    if selected_page == "Produção do dia":
        st.title("Produção do dia", icon=":material/monitoring:")
        st.caption("Rota, projeção de O.S. e volumetria da base diária carregada.")
    else:
        st.title("Painel de atividades ABCDM", icon=":material/assignment:")
        st.caption("Acompanhamento das ordens de serviço da base TOTALE.")

    if uploaded_file is None:
        st.info("Carregue um arquivo CSV ou XLSX pela sidebar para visualizar os dados.")
        st.stop()

    try:
        activities = load_activities(uploaded_file.getvalue(), uploaded_file.name)
    except (
        UnicodeDecodeError,
        pd.errors.ParserError,
        pd.errors.EmptyDataError,
        InvalidFileException,
        BadZipFile,
        ValueError,
    ) as error:
        st.error(f"Não foi possível interpretar o arquivo enviado: {error}")
        st.stop()

    missing_columns = [column for column in REQUIRED_COLUMNS if column not in activities]
    if missing_columns:
        st.error(
            "O arquivo não contém todas as colunas necessárias para o painel: "
            + ", ".join(missing_columns)
        )
        st.stop()

    prepared = prepare_activities(activities)
    activities = prepared.data
    contract_column = prepared.contract_column
    baixa_column = prepared.baixa_column
    team_assets = load_asset_snapshot()
    activities = add_team_metadata(activities, team_assets)
    team_selections = render_team_filters(activities, team_assets is not None)
    team_filtered = filter_activities(activities, team_selections, "", [])

    if selected_page == "Produção do dia":
        render_producao_page(
            uploaded_file, team_filtered, contract_column, baixa_column
        )
        return

    filtered = team_filtered
    report_filters = dict(team_selections)

    date_values = [
        value for value in activities["Data"].unique() if value and value.strip()
    ]
    date_caption = f" · {', '.join(date_values)}" if date_values else ""
    st.caption(f"Arquivo: {uploaded_file.name}{date_caption}")
    show_date = len(date_values) > 1
    if contract_column:
        st.caption(f"Contratos vazios removidos: {prepared.removed_empty_contracts}")
    else:
        st.warning(
            "O CSV não contém coluna de contrato; "
            "não foi possível remover contratos vazios."
        )
    if not baixa_column:
        st.info("Nenhuma coluna de código/baixa foi encontrada no CSV.")

    status_values = filtered["Status da Atividade"].str.casefold()
    completed_count = int(status_values.str.contains("conclu", regex=False).sum())
    pending_count = int(status_values.eq("pendente").sum())
    in_route_count = int(status_values.eq("em rota").sum())
    total_count = len(filtered)
    work_order_count = count_orders(filtered)

    metric_columns = st.columns(5)
    card_accents = ["blue", "navy", "green", "orange", "red"]
    for column, label, value, accent in zip(
        metric_columns,
        ["Atividades", "Ordens de serviço (O.S.)", "Concluídas", "Pendentes", "Em rota"],
        [total_count, work_order_count, completed_count, pending_count, in_route_count],
        card_accents,
    ):
        with column:
            render_totale_metric_card(
                label,
                f"{value:,}".replace(",", "."),
                accent=accent,
            )

    if filtered.empty:
        st.info("Nenhuma atividade encontrada com os filtros selecionados.")
    else:
        # Padrão Resumo + Detalhe: a aba Resumo concentra os indicadores
        # principais; as abas de detalhe empilham os painéis sem seletor e a
        # aba Quebra geral traz o super relatório de quebra da base.
        resumo_tab, equipe_tab, operacao_tab, quebra_tab = st.tabs(
            [
                ":material/analytics: Resumo",
                ":material/groups: Detalhe — Equipe e cidade",
                ":material/settings: Detalhe — Operação",
                ":material/report_problem: Quebra geral",
            ]
        )
        with resumo_tab:
            render_torre_controle_dia(filtered)
            st.divider()
            render_overview(filtered)

        with equipe_tab:
            render_produtividade_meta(filtered)
            st.divider()
            render_technicians(filtered)
            st.divider()
            render_capacidade_demanda(filtered)
            st.divider()
            render_team_load(filtered)
            st.divider()
            render_cities(filtered)
            st.divider()
            render_management_summary(filtered, uploaded_file.name, report_filters)

        with operacao_tab:
            render_break_dashboard(filtered)
            st.divider()
            render_reincidencia_quebras(filtered)
            st.divider()
            render_demand_heatmap(filtered)
            st.divider()
            render_activity_list(filtered, show_date, contract_column, baixa_column)

        with quebra_tab:
            render_quebra_geral(
                filtered,
                uploaded_file.name,
                selected_date=", ".join(sorted(date_values)),
            )


if __name__ == "__main__":
    main()

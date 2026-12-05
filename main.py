from io import BytesIO
from math import cos, log2, radians, sqrt
from pathlib import Path
import re
from typing import Any, NamedTuple, cast
import unicodedata

import pandas as pd
import pydeck as pdk
import streamlit as st

from atividades import (
    ASSET_FLAG_COLUMN,
    ASSET_JOIN_COLUMNS,
    NOT_LISTED_LABEL,
    COMPLETION_COLORS,
    STATUS_COLORS,
    TIME_COLOR,
    add_derived_columns,
    attach_assets,
    city_coordinates,
    completion_color,
    distinct_values,
    format_decimal,
    format_duration,
    format_integer,
    format_percent,
    most_frequent_type,
    normalize_time,
    status_groups,
    summarize_by,
    summary_csv,
    summary_table,
)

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
EMPTY_VALUES = {"", "nan", "none", "null", "<na>"}

CHART_ROW_LIMIT = 15
# Quantidade de nomes citados no aviso de técnicos fora da lista de ativos.
UNLISTED_NAME_LIMIT = 10
# Fatias da rosca menores que esta fração não recebem o número dentro dela.
PIE_LABEL_MIN_SHARE = 0.04
MAP_HEIGHT = 460
# Largura estimada do mapa na tela, usada apenas para calcular o zoom inicial.
MAP_WIDTH = 980
MAP_MIN_RADIUS = 350
MAP_MAX_RADIUS = 1500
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
    value = value.strip()
    match = re.search(r"\b(\d{3})\b", value)
    if match and match.group(1) in mapping:
        description = mapping[match.group(1)][0]
        return f"{match.group(1)} - {description}"
    return value or "Não informado"


def baixa_status(value: str, mapping: dict[str, tuple[str, str]]) -> str:
    match = re.search(r"\b(\d{3})\b", value)
    key = match.group(1) if match else normalize_header(value.strip())
    return mapping.get(key, ("", "Não mapeado"))[1]


@st.cache_data(show_spinner=False)
def load_activities(contents: bytes) -> pd.DataFrame:
    return pd.read_csv(
        BytesIO(contents),
        encoding="utf-8-sig",
        dtype=str,
        keep_default_na=False,
    )


@st.cache_data(show_spinner=False)
def load_assets(contents: bytes) -> pd.DataFrame:
    return pd.read_csv(
        BytesIO(contents),
        encoding="utf-8-sig",
        dtype=str,
        keep_default_na=False,
    )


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
    for column in REQUIRED_COLUMNS:
        activities[column] = activities[column].astype("string").str.strip()

    # Contratos sem identificação não representam uma ordem válida para este painel.
    contract_column = find_column(list(activities.columns), "contrato")
    removed_empty_contracts = 0
    if contract_column:
        contract_values = activities[contract_column].astype("string").str.strip()
        activities[contract_column] = contract_values
        has_contract = ~contract_values.str.casefold().isin(EMPTY_VALUES)
        removed_empty_contracts = int((~has_contract).sum())
        activities = activities[has_contract]

    activities = activities[
        ~activities["Status da Atividade"].str.casefold().str.contains(
            "suspens", regex=False
        )
    ].copy()

    baixa_column = find_column(list(activities.columns), "baixa")
    if baixa_column:
        baixa_descriptions = load_baixas()
        activities["_Baixa"] = activities[baixa_column].map(
            lambda value: baixa_label(str(value), baixa_descriptions)
        )
        activities["_StatusBaixa"] = activities[baixa_column].map(
            lambda value: baixa_status(str(value), baixa_descriptions)
        )

    return PreparedActivities(
        add_derived_columns(activities),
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
        if values:
            filtered = filtered[filtered[column].isin(values)]
    # Sem linhas, a redução linha a linha falha nas colunas de texto do pandas 3.
    if filtered.empty or not search.strip():
        return filtered
    matches = filtered[searchable_columns].apply(
        lambda column: column.str.contains(search.strip(), case=False, regex=False)
    )
    return filtered[matches.any(axis=1)]


def chart_height(row_count: int) -> int:
    """Altura do gráfico de barras de acordo com a quantidade de categorias."""
    return min(900, max(340, 110 + 30 * row_count))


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
    """Zoom que enquadra as cidades do mapa, com folga ao redor."""
    latitude_fraction = max(latitude_span, 0.01) / 360 / cos(radians(latitude))
    longitude_fraction = max(longitude_span, 0.01) / 360
    # O deck.gl mede o mundo em blocos de 512 px: cada zoom dobra esse tamanho.
    zoom_latitude = log2(0.75 * MAP_HEIGHT / (latitude_fraction * 512))
    zoom_longitude = log2(0.75 * MAP_WIDTH / (longitude_fraction * 512))
    return max(4.0, min(12.5, zoom_latitude, zoom_longitude))


def city_map(summary: pd.DataFrame) -> pdk.Deck | None:
    """Mapa com um círculo por cidade: tamanho pelo volume, cor pela conclusão."""
    coordinates = [city_coordinates(city) for city in summary["Cidade"]]
    located = summary[[value is not None for value in coordinates]].copy()
    located["Latitude"] = [value[0] for value in coordinates if value is not None]
    located["Longitude"] = [value[1] for value in coordinates if value is not None]
    if located.empty:
        return None

    # Centraliza o mapa na caixa que involve todas as cidades.
    latitude = float(located["Latitude"].min() + located["Latitude"].max()) / 2
    longitude = float(located["Longitude"].min() + located["Longitude"].max()) / 2
    zoom = fit_zoom(
        float(located["Latitude"].max() - located["Latitude"].min()),
        float(located["Longitude"].max() - located["Longitude"].min()),
        latitude,
    )

    largest = int(located["Total"].max())
    points = pd.DataFrame(
        {
            "cidade": located["Cidade"],
            "total": located["Total"].map(format_integer),
            "conclusao": located["Conclusão"].map(format_percent),
            "tempo": located["Tempo médio (min)"].map(format_duration),
            "latitude": located["Latitude"],
            "longitude": located["Longitude"],
            "raio": MAP_MIN_RADIUS
            + (MAP_MAX_RADIUS - MAP_MIN_RADIUS) * (located["Total"] / largest).map(sqrt),
            "cor": [completion_color(rate) + [200] for rate in located["Conclusão"]],
        }
    )

    circles = pdk.Layer(
        "ScatterplotLayer",
        data=points,
        get_position="[longitude, latitude]",
        get_radius="raio",
        get_fill_color="cor",
        get_line_color=MAP_OUTLINE_COLOR,
        radius_min_pixels=6,
        line_width_min_pixels=1.5,
        stroked=True,
        filled=True,
        pickable=True,
        auto_highlight=True,
        highlight_color=[255, 255, 255, 70],
    )
    return pdk.Deck(
        layers=[circles],
        initial_view_state=pdk.ViewState(
            latitude=latitude, longitude=longitude, zoom=zoom, pitch=0
        ),
        map_provider="carto",
        map_style="light",
        tooltip=cast(Any, {
            "html": (
                "<b>{cidade}</b><br>Atividades: {total}<br>"
                "Conclusão: {conclusao}<br>Tempo médio: {tempo}"
            ),
            "style": {
                "backgroundColor": "#262730",
                "color": "#FAFAFA",
                "fontSize": "13px",
                "padding": "8px 10px",
            },
        }),
    )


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
        assets[column] = assets[column].astype("string").str.strip()

    status_key = assets["Situação"].map(normalize_header)
    totals = {
        "Cadastrados": len(assets),
        "Ativos": int(status_key.eq("ativo").sum()),
        "Em férias": int(status_key.eq("ferias").sum()),
        "Afastados / inoperantes": int(status_key.isin(["afastado", "inoperante"]).sum()),
    }
    metric_columns = st.columns(4)
    for column, (label, value) in zip(metric_columns, totals.items()):
        with column:
            st.metric(label, f"{value:,}".replace(",", "."))

    situations = sorted(value for value in assets["Situação"].unique() if value)
    default_situations = [value for value in situations if normalize_header(value) == "ativo"]
    bases = sorted(value for value in assets["Base"].unique() if value)
    units = sorted(value for value in assets["U.N."].unique() if value)
    monitors = sorted(value for value in assets["Monitor"].unique() if value)

    with st.sidebar:
        st.header("Filtros da lista de ativos")
        selected_situations = st.multiselect(
            "Situação", situations, default=default_situations
        )
        selected_bases = st.multiselect("Base", bases)
        selected_units = st.multiselect("U.N.", units)
        selected_monitors = st.multiselect("Monitor", monitors)
        asset_search = st.text_input(
            "Buscar técnico, RE ou login",
            placeholder="Nome, RE ou login",
            type="search",
            key="assets_search",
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
    st.dataframe(
        asset_table,
        hide_index=True,
        height=560,
        alt="Lista de técnicos filtrada por situação, base, unidade e monitor",
    )
    st.download_button(
        "Baixar lista filtrada",
        data=asset_table.to_csv(index=False).encode("utf-8-sig"),
        file_name="lista_de_ativos_filtrada.csv",
        mime="text/csv",
        icon=":material/download:",
    )


def task_count_column(frame: pd.DataFrame) -> str | None:
    return find_column(list(frame.columns), "total de tarefas")


def count_orders(
    frame: pd.DataFrame,
    mask: pd.Series | None = None,
    identity_column: str | None = None,
) -> int:
    selected = frame if mask is None else frame.loc[mask]
    if identity_column:
        return len(entity_set(selected, identity_column))

    count_column = task_count_column(selected)
    if count_column:
        values = selected[count_column].astype("string").str.strip()
        values = values.str.replace(".", "", regex=False).str.replace(",", ".", regex=False)
        numeric = pd.to_numeric(values, errors="coerce")
        if numeric.notna().any():
            return int(numeric.fillna(0).sum())

    order_ids = selected["Número da WO"].astype("string").str.strip()
    return int(order_ids[order_ids.ne("")].nunique())


def entity_set(frame: pd.DataFrame, column: str) -> set[str]:
    values = frame[column].astype("string").str.strip()
    return set(values[values.ne("")].tolist())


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


def render_projection_page(
    activities: pd.DataFrame,
    contract_column: str | None,
    baixa_column: str | None,
    source_name: str,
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

    type_columns = [
        column
        for column in (
            "Tipo de Atividade.1",
            "Tipo de Serviço",
            "Tipo O.S 1",
            "Tipo O.S.1",
            "ATIVIDADES",
            "QUEBRAS",
            "PME",
            "Habilidade de Trabalho",
        )
        if column in data.columns
    ]
    type_text = data[type_columns].fillna("").astype("string").agg(" ".join, axis=1)
    data["_TipoNormalizado"] = type_text.map(normalize_header)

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

    with st.sidebar:
        st.header("Parâmetros da projeção")
        selected_date = st.selectbox("Data da rota", dates, index=len(dates) - 1)
        projected_average = st.number_input(
            "Prévia média de O.S. por técnico",
            min_value=0.0,
            max_value=30.0,
            value=5.3,
            step=0.1,
            help="Estimativa usada para projetar O.S. executadas = técnicos com rota × média prevista.",
        )
        target_break_percent = st.number_input(
            "Meta de quebra (%)", min_value=0, max_value=100, value=20, step=1
        )

    if selected_date is None:
        return

    day = data.loc[data["Data"].eq(selected_date)].copy()
    route_technicians = entity_set(day, "Recurso")
    technician_count = len(route_technicians)
    total_orders = count_orders(day)
    executed_orders = count_orders(day, day["_Executada"])
    unproductive_orders = count_orders(day, day["_Improdutiva"])
    pending_orders = count_orders(day, day["_Pendente"])
    route_completion = executed_orders / total_orders if total_orders else 0.0
    projected_orders = round(technician_count * projected_average)
    area_column = find_column(list(day.columns), "area") or "Cidade"
    area_values = day[area_column].astype("string").str.strip()
    areas_count = int(area_values[area_values.notna() & area_values.ne("")].nunique())

    if contract_column:
        overall_break, executed_contracts, unproductive_contracts = break_rate(
            day, contract_column
        )
    else:
        overall_break, executed_contracts, unproductive_contracts = break_rate(
            day, None
        )
    route_entity_label = "contratos" if contract_column else "O.S."

    dates_before = [value for value in dates if value != selected_date]
    previous_date = max(
        (value for value in dates_before if pd.to_datetime(value, dayfirst=True, errors="coerce")
         <= pd.to_datetime(selected_date, dayfirst=True, errors="coerce")),
        key=lambda value: pd.to_datetime(value, dayfirst=True, errors="coerce"),
        default=None,
    )
    if previous_date is not None:
        previous_day = data.loc[data["Data"].eq(previous_date)]
        route_identity = contract_column or "Número da WO"
        previous_routes = entity_set(previous_day, route_identity)
        current_routes = entity_set(day, route_identity)
        gained_routes = current_routes - previous_routes
        lost_routes = previous_routes - current_routes
        gained_orders = count_orders(
            day,
            day[route_identity].astype("string").str.strip().isin(gained_routes),
        )
        lost_orders = count_orders(
            previous_day,
            previous_day[route_identity].astype("string").str.strip().isin(lost_routes),
        )
    else:
        gained_routes = lost_routes = set()
        gained_orders = lost_orders = 0

    render_totale_overview_bar(technician_count, projected_average, overall_break)

    hero_columns = st.columns([1, 1, 1, 1])
    with hero_columns[0]:
        with st.container(border=True):
            st.metric(
                "Rota concluída",
                f"{route_completion:.1%}".replace(".", ","),
                help=f"{executed_orders} de {total_orders} O.S. executadas na rota.",
            )
            st.caption(f"{executed_orders} de {total_orders} O.S.")
    with hero_columns[1]:
        with st.container(border=True):
            st.metric("Projeção de O.S. executadas", f"{projected_orders:,}".replace(",", "."))
            st.caption(f"Meta de {target_break_percent}% de quebra")
    with hero_columns[2]:
        with st.container(border=True):
            st.metric("Ganho de O.S.", gained_orders)
            st.caption(f"{len(gained_routes)} {route_entity_label} entraram na rota")
    with hero_columns[3]:
        with st.container(border=True):
            st.metric("Perda de O.S.", lost_orders)
            st.caption(f"{len(lost_routes)} {route_entity_label} saíram da rota")

    with st.container(border=True):
        if area_column == "Cidade":
            st.caption("Áreas de atendimento (estimadas por cidade)")
        else:
            st.caption("Quantidade de áreas de atendimento")
        st.metric("Áreas / cidades", areas_count)

    st.subheader("Produção da rota")
    progress_columns = st.columns([1, 5])
    progress_columns[0].metric("O.S. executadas", executed_orders)
    progress_columns[1].progress(
        min(max(route_completion, 0.0), 1.0),
        text=f"{executed_contracts} {route_entity_label} executados · {unproductive_contracts} improdutivos",
    )

    type_key = data["_TipoNormalizado"]
    executed_adhesion = count_orders(
        day,
        day["_Executada"] & day["_NovosDomicilios"],
    )
    executed_slots = count_orders(
        day,
        day["_Executada"]
        & type_key.loc[day.index].str.contains("encaix", regex=False),
    )
    detail_columns = st.columns(4)
    detail_metrics = [
        ("ADESÃO (ND) executadas", executed_adhesion),
        ("O.S. improdutivas", unproductive_orders),
        ("O.S. pendentes", pending_orders),
        ("O.S. dos encaixes", executed_slots),
    ]
    for column, (label, value) in zip(detail_columns, detail_metrics):
        with column:
            with st.container(border=True):
                st.metric(label, value)

    category_specs = [
        ("Quebra de novos domicílios", "_NovosDomicilios"),
        ("Quebra PME", "_PME"),
        ("Quebra de migração", "_Migracao"),
    ]
    category_columns = st.columns(3)
    for column, (title, category_column) in zip(category_columns, category_specs):
        category_mask = day[category_column].fillna(False)
        category_rows = day.loc[category_mask]
        category_executed = count_orders(category_rows, category_rows["_Executada"])
        category_unproductive = count_orders(category_rows, category_rows["_Improdutiva"])
        denominator = category_executed + category_unproductive
        category_rate = category_unproductive / denominator if denominator else 0.0
        with column:
            with st.container(border=True):
                st.caption(title)
                st.metric("Quebra", f"{category_rate:.1%}".replace(".", ","))
                st.caption(
                    f"{category_unproductive} improdutivas · "
                    f"{count_orders(category_rows)} O.S. da categoria no dia"
                )

    monitor_lookup = technician_monitor_lookup()
    day["_Monitor"] = day["Recurso"].map(
        lambda value: monitor_lookup.get(normalize_header(str(value).strip()), "Não mapeado")
    )
    monitor_rows: list[dict[str, object]] = []
    for monitor, group in day.groupby("_Monitor", dropna=False):
        techs = len(entity_set(group, "Recurso"))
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

    st.subheader("Resumo por monitor")
    st.dataframe(
        pd.DataFrame(monitor_rows),
        hide_index=True,
        width="stretch",
        alt="Resumo por monitor com técnicos, projeção, produtividade e quebra",
    )
    st.caption(f"Total de O.S. executadas sem encaixes: {executed_orders - executed_slots}")
    st.caption(f"Total de O.S. executadas + encaixes executados: {executed_orders}")
    st.caption(
        f"{route_entity_label.capitalize()}: {executed_contracts} executados · "
        f"{unproductive_contracts} improdutivos"
    )
    if previous_date is None:
        st.info("Ganho/perda de rota fica disponível quando o CSV contém mais de uma data.")
    if not baixa_column:
        st.warning("A projeção não encontrou uma coluna de código de baixa; O.S. improdutivas podem não estar classificadas.")
    st.caption(
        "Retornos, cancelados, suspensos e não concluídos foram excluídos. "
        "Quebra = O.S. improdutivas ÷ (O.S. improdutivas + O.S. produtivas). "
        "Média O.S./técnico = O.S. executadas ÷ técnicos com rota. "
        "Projeção = técnicos com rota × média prevista."
    )
    st.caption(f"Fonte: {source_name} · Data selecionada: {selected_date}")


def render_overview(activities: pd.DataFrame) -> None:
    chart_columns = st.columns(2)
    status_data = (
        activities["Status da Atividade"]
        .replace("", "Não informado")
        .value_counts()
        .rename_axis("Status")
        .reset_index(name="Atividades")
    )
    # Fatias pequenas não cabem no rótulo; o número delas fica só no tooltip.
    status_share = status_data["Atividades"] / status_data["Atividades"].sum()
    status_data["Rótulo"] = status_data["Atividades"].astype(str).where(
        status_share >= PIE_LABEL_MIN_SHARE, ""
    )

    typed_activities = activities.loc[
        activities["Tipo de Atividade.1"] != "", "Tipo de Atividade.1"
    ]
    untyped_count = len(activities) - len(typed_activities)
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
                                "encode": {
                                    "x": "Atividades",
                                    "y": "Tipo de atividade",
                                },
                                "label": {"show": True, "position": "right"},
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

    # Cruza cada técnico das OS com a lista de ativos, por nome, login ou RE.
    assets = load_asset_snapshot()
    summary = attach_assets(summary, assets)
    unlisted = (
        summary.loc[summary[ASSET_FLAG_COLUMN] == NOT_LISTED_LABEL, "Técnico"].tolist()
        if assets is not None
        else []
    )

    missing_count = len(activities) - int(summary["Total"].sum())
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
        st.caption(
            f"Dados cadastrais: {ASSETS_FILE.name} · "
            f"{format_integer(len(summary) - len(unlisted))} de "
            f"{format_integer(len(summary))} técnicos na lista de ativos · "
            f"[Abrir planilha original]({ASSETS_SHEET_URL})"
        )
    st.dataframe(
        summary_table(summary, "Técnico", extra_columns, front_columns),
        hide_index=True,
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

    missing_count = len(activities) - int(summary["Total"].sum())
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

    st.subheader("Mapa das cidades")
    city_deck = city_map(summary)
    if city_deck is None:
        st.info("Nenhuma das cidades do recorte possui coordenadas cadastradas.")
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
            "O tamanho do círculo indica a quantidade de OS da cidade. "
            "Passe o mouse sobre uma cidade para ver os números."
        )
        st.pydeck_chart(
            city_deck,
            height=MAP_HEIGHT,
            alt="Mapa das cidades com círculos proporcionais ao volume de OS",
        )
        unknown_cities = [
            city for city in summary["Cidade"] if city_coordinates(city) is None
        ]
        if unknown_cities:
            st.caption(
                "Sem coordenadas no mapa: " + ", ".join(sorted(unknown_cities)) + "."
            )

    st.subheader("Resumo por cidade")
    column_config = summary_column_config("Cidade", width=165)
    column_config["Técnicos"] = st.column_config.NumberColumn(
        "Técnicos",
        format="localized",
        width=70,
        help="Técnicos distintos com OS na cidade.",
    )
    st.dataframe(
        summary_table(summary, "Cidade", ["Técnicos"]),
        hide_index=True,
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
    st.dataframe(
        displayed_table,
        hide_index=True,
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


def aplicar_estilo_totale() -> None:
    """Usa o sistema visual TOTALE: azul-marinho, laranja e cartões leves."""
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
        [data-testid="stAppViewContainer"] { background: var(--totale-page); }
        [data-testid="stMainBlockContainer"] {
            padding-top: 1.35rem;
            padding-bottom: 2rem;
            max-width: 1560px;
        }
        h1, h2, h3 { color: var(--totale-navy); }
        [data-testid="stMetric"] {
            background: var(--totale-surface);
            border: 1px solid var(--totale-border);
            border-radius: 12px;
            padding: 13px 16px;
            box-shadow: 0 2px 8px rgba(1, 40, 105, .045);
        }
        [data-testid="stMetricLabel"] { color: var(--totale-muted); }
        [data-testid="stMetricValue"] {
            color: var(--totale-ink);
            font-variant-numeric: tabular-nums;
        }
        [data-testid="stSidebar"] {
            background: var(--totale-navy);
            border-right: 1px solid rgba(255,255,255,.12);
        }
        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"],
        [data-testid="stSidebar"] [data-testid="stWidgetLabel"] {
            color: #FFFFFF;
        }
        [data-testid="stSidebar"] [data-testid="stRadio"] label {
            color: #FFFFFF;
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
            font-size: .75rem;
            font-weight: 700;
            white-space: nowrap;
        }
        .totale-chip-accent { color: #C2410C; }
        @media (max-width: 700px) {
            [data-testid="stMainBlockContainer"] { padding: .8rem .75rem 1.5rem; }
            .totale-overview-bar { align-items: flex-start; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_totale_overview_bar(
    technicians: int, projected_average: float, break_percent: float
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
    aplicar_estilo_totale()

    selected_page = st.sidebar.radio(
        "Painel",
        ["Atividades", "Lista de ativos", "Acompanhamento e projeção"],
        horizontal=False,
    )
    if selected_page == "Lista de ativos":
        render_assets_page()
        return

    if selected_page == "Acompanhamento e projeção":
        st.title("Acompanhamento e projeção", icon=":material/monitoring:")
        st.caption("Carregue a base diária para acompanhar a rota e projetar as O.S.")
    else:
        st.title("Painel de atividades ABCDM", icon=":material/assignment:")
        st.caption("Acompanhamento das ordens de serviço da base TOTALE.")

    uploaded_file = st.file_uploader(
        "Carregar outro arquivo CSV",
        type=["csv"],
        help="Selecione o arquivo CSV para atualizar o painel.",
    )

    if uploaded_file is None:
        st.info("Carregue um arquivo CSV para visualizar as atividades.")
        st.stop()

    try:
        activities = load_activities(uploaded_file.getvalue())
    except (
        UnicodeDecodeError,
        pd.errors.ParserError,
        pd.errors.EmptyDataError,
    ) as error:
        st.error(f"Não foi possível interpretar o CSV enviado: {error}")
        st.stop()

    missing_columns = [column for column in REQUIRED_COLUMNS if column not in activities]
    if missing_columns:
        st.error(
            "O CSV não contém todas as colunas necessárias para o painel: "
            + ", ".join(missing_columns)
        )
        st.stop()

    prepared = prepare_activities(activities)
    activities = prepared.data
    contract_column = prepared.contract_column
    baixa_column = prepared.baixa_column
    if selected_page == "Acompanhamento e projeção":
        render_projection_page(activities, contract_column, baixa_column, uploaded_file.name)
        return

    statuses = sorted(
        status for status in activities["Status da Atividade"].unique() if status
    )
    activity_types = sorted(
        activity_type
        for activity_type in activities["Tipo de Atividade.1"].unique()
        if activity_type
    )
    cities = sorted(city for city in activities["Cidade"].unique() if city)

    with st.sidebar:
        st.header("Filtros")
        selected_statuses = st.multiselect("Status", statuses)
        selected_types = st.multiselect("Tipo de atividade", activity_types)
        selected_cities = st.multiselect("Cidade", cities)
        selected_baixas = (
            st.multiselect("Código de baixa", sorted(activities["_Baixa"].unique()))
            if baixa_column
            else []
        )
        selected_baixa_statuses = (
            st.multiselect("Situação da baixa", sorted(activities["_StatusBaixa"].unique()))
            if baixa_column
            else []
        )
        search = st.text_input(
            "Buscar atividade",
            placeholder="Técnico, endereço ou número da O.S.",
            type="search",
        )

    selections = {
        "Status da Atividade": selected_statuses,
        "Tipo de Atividade.1": selected_types,
        "Cidade": selected_cities,
    }
    if baixa_column:
        selections["_Baixa"] = selected_baixas
        selections["_StatusBaixa"] = selected_baixa_statuses
    searchable_columns = [
        "Recurso",
        "Endereço",
        "Cidade",
        "Número da WO",
        "Tipo de Atividade.1",
    ]
    if contract_column:
        searchable_columns.append(contract_column)
    if baixa_column:
        searchable_columns.append("_Baixa")

    filtered = filter_activities(activities, selections, search, searchable_columns)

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
    for column, label, value in zip(
        metric_columns,
        ["Atividades", "Ordens de serviço (O.S.)", "Concluídas", "Pendentes", "Em rota"],
        [total_count, work_order_count, completed_count, pending_count, in_route_count],
    ):
        column.metric(label, f"{value:,}".replace(",", "."))

    if filtered.empty:
        st.info("Nenhuma atividade encontrada com os filtros selecionados.")
    else:
        overview_tab, technicians_tab, cities_tab = st.tabs(
            ["Visão geral", "Produtividade por técnico", "Desempenho por cidade"]
        )
        with overview_tab:
            render_overview(filtered)
        with technicians_tab:
            render_technicians(filtered)
        with cities_tab:
            render_cities(filtered)

    render_activity_list(filtered, show_date, contract_column, baixa_column)


if __name__ == "__main__":
    main()

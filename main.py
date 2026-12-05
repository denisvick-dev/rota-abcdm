
from io import BytesIO
from pathlib import Path
import re
import unicodedata

import pandas as pd
import streamlit as st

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

st.set_page_config(
    page_title="Painel ABCDM",
    page_icon=":material/assignment:",
    layout="wide",
)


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


selected_page = st.sidebar.radio(
    "Painel",
    ["Atividades", "Lista de ativos"],
    horizontal=True,
)
if selected_page == "Lista de ativos":
    render_assets_page()
    st.stop()

st.title("Painel de atividades ABCDM", icon=":material/assignment:")
st.caption("Acompanhamento das ordens de serviço da base TOTALE.")

uploaded_file = st.file_uploader(
    "Carregar outro arquivo CSV",
    type=["csv"],
    help="Selecione o arquivo CSV para atualizar o painel.",
)

if uploaded_file is not None:
    csv_contents = uploaded_file.getvalue()
    source_name = uploaded_file.name
else:
    st.info("Carregue um arquivo CSV para visualizar as atividades.")
    st.stop()

try:
    activities = load_activities(csv_contents)
except (UnicodeDecodeError, pd.errors.ParserError, pd.errors.EmptyDataError) as error:
    st.error(f"Não foi possível interpretar o CSV enviado: {error}")
    st.stop()

missing_columns = [column for column in REQUIRED_COLUMNS if column not in activities]
if missing_columns:
    st.error(
        "O CSV não contém todas as colunas necessárias para o painel: "
        + ", ".join(missing_columns)
    )
    st.stop()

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
    activities = activities[has_contract].copy()

activities = activities[
    ~activities["Status da Atividade"].str.casefold().str.contains(
        "suspens", regex=False
    )
].copy()

baixa_column = find_column(list(activities.columns), "baixa")
baixa_descriptions = load_baixas()
if baixa_column:
    activities["_Baixa"] = activities[baixa_column].map(
        lambda value: baixa_label(str(value), baixa_descriptions)
    )
    activities["_StatusBaixa"] = activities[baixa_column].map(
        lambda value: baixa_status(str(value), baixa_descriptions)
    )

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

filtered = activities
if selected_statuses:
    filtered = filtered[filtered["Status da Atividade"].isin(selected_statuses)]
if selected_types:
    filtered = filtered[filtered["Tipo de Atividade.1"].isin(selected_types)]
if selected_cities:
    filtered = filtered[filtered["Cidade"].isin(selected_cities)]
if selected_baixas:
    filtered = filtered[filtered["_Baixa"].isin(selected_baixas)]
if selected_baixa_statuses:
    filtered = filtered[filtered["_StatusBaixa"].isin(selected_baixa_statuses)]
if search.strip():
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
    matches = filtered[searchable_columns].apply(
        lambda column: column.str.contains(search.strip(), case=False, regex=False)
    )
    filtered = filtered[matches.any(axis=1)]

date_values = [
    value for value in activities["Data"].unique() if value and value.strip()
]
date_caption = f" · {', '.join(date_values)}" if date_values else ""
st.caption(f"Arquivo: {source_name}{date_caption}")
if contract_column:
    st.caption(f"Contratos vazios removidos: {removed_empty_contracts}")
else:
    st.warning("O CSV não contém coluna de contrato; não foi possível remover contratos vazios.")
if not baixa_column:
    st.info("Nenhuma coluna de código/baixa foi encontrada no CSV.")

status_values = filtered["Status da Atividade"].str.casefold()
completed_count = int(status_values.str.contains("conclu", regex=False).sum())
pending_count = int(status_values.eq("pendente").sum())
in_route_count = int(status_values.eq("em rota").sum())
total_count = len(filtered)
work_order_values = filtered["Número da WO"].astype("string").str.strip()
work_order_count = int(work_order_values[work_order_values.ne("")].nunique())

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
    chart_columns = st.columns(2)
    status_data = (
        filtered["Status da Atividade"]
        .replace("", "Não informado")
        .value_counts()
        .rename_axis("Status")
        .reset_index(name="Atividades")
    )
    activity_data = (
        filtered["Tipo de Atividade.1"]
        .replace("", "Não informado")
        .value_counts()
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
                            "radius": ["45%", "72%"],
                            "label": {"formatter": "{b}: {c}"},
                            "encode": {
                                "itemName": "Status",
                                "value": "Atividades",
                            },
                        }
                    ],
                },
                alt="Quantidade de atividades em cada status selecionado",
            )

    with chart_columns[1]:
        with st.container(border=True):
            st.subheader("Principais tipos de atividade")
            st.echarts_chart(
                {
                    "dataset": {"source": activity_data},
                    "tooltip": {"trigger": "axis"},
                    "grid": {"left": 12, "right": 28, "top": 12, "bottom": 12},
                    "xAxis": {"type": "value"},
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

st.subheader("Lista de atividades")
table_columns = [
    "Recurso",
    "Status da Atividade",
    "Tipo de Atividade.1",
    "Cidade",
    "Endereço",
    "Número da WO",
    "Data",
    "Início",
    "Fim",
]
if contract_column:
    table_columns.insert(5, contract_column)
if baixa_column:
    baixa_index = 6 if contract_column else 5
    table_columns.insert(baixa_index, "_Baixa")
    table_columns.insert(baixa_index + 1, "_StatusBaixa")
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
activity_table = filtered[table_columns].rename(columns=table_labels)

st.dataframe(
    activity_table,
    hide_index=True,
    height=520,
    alt="Atividades filtradas com técnico, status, endereço e horários",
)
st.download_button(
    "Baixar atividades filtradas",
    data=activity_table.to_csv(index=False).encode("utf-8-sig"),
    file_name="atividades_abcdm_filtradas.csv",
    mime="text/csv",
    icon=":material/download:",
)

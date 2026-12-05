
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


def count_orders(frame: pd.DataFrame, mask: pd.Series | None = None) -> int:
    selected = frame if mask is None else frame.loc[mask]
    order_ids = selected["Número da WO"].astype("string").str.strip()
    return int(order_ids[order_ids.ne("")].nunique())


def entity_set(frame: pd.DataFrame, column: str) -> set[str]:
    values = frame[column].astype("string").str.strip()
    return set(values[values.ne("")].tolist())


def break_rate(frame: pd.DataFrame, contract_column: str | None) -> tuple[float, int, int]:
    identity_column = contract_column or "Número da WO"
    executed = entity_set(frame.loc[frame["_Executada"]], identity_column)
    unproductive = entity_set(frame.loc[frame["_Improdutiva"]], identity_column) - executed
    denominator = len(executed | unproductive)
    return (len(unproductive) / denominator if denominator else 0.0, len(executed), len(unproductive))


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
    excluded = status_key.map(
        lambda value: any(
            marker in value
            for marker in ("cancel", "retorn", "suspens", "nao conclu")
        )
    )
    data = data.loc[~excluded].copy()
    status_key = data["Status da Atividade"].map(normalize_header)
    if baixa_column and "_StatusBaixa" in data:
        baixa_key = data["_StatusBaixa"].map(normalize_header)
    else:
        baixa_key = pd.Series("", index=data.index, dtype="string")

    data["_Improdutiva"] = baixa_key.eq("nao executada") | status_key.str.contains(
        "improdutiv", regex=False
    )
    data["_Executada"] = (
        baixa_key.eq("executada") | status_key.str.contains("conclu|execut", regex=True)
    ) & ~data["_Improdutiva"]
    data["_Pendente"] = ~(data["_Executada"] | data["_Improdutiva"])
    data["_TipoNormalizado"] = data["Tipo de Atividade.1"].map(normalize_header)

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
    areas_count = int(
        day[area_column].astype("string").str.strip().replace("", pd.NA).nunique()
    )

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

    top_metrics = st.columns(3)
    top_metrics[0].metric("Técnicos com rota", technician_count)
    top_metrics[1].metric("Prévia média O.S./técnico", f"{projected_average:.1f}".replace(".", ","))
    top_metrics[2].metric("Quebra geral", f"{overall_break:.1%}".replace(".", ","))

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
        day["_Executada"]
        & (type_key.loc[day.index].str.contains(r"adesao|\bnd\b|novo domicil", regex=True)),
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
        ("Quebra de novos domicílios", r"adesao|\bnd\b|novo domicil"),
        ("Quebra PME", r"\bpme\b|empresarial"),
        ("Quebra de migração", "migr"),
    ]
    category_columns = st.columns(3)
    for column, (title, pattern) in zip(category_columns, category_specs):
        category_mask = day["_TipoNormalizado"].str.contains(pattern, regex=True)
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
            group["_Executada"]
            & group["_TipoNormalizado"].str.contains(r"adesao|\bnd\b|novo domicil", regex=True),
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
    break_entity = "contratos" if contract_column else "O.S."
    st.caption(
        "Retornos, cancelados, suspensos e não concluídos foram excluídos. "
        f"Quebra = {break_entity} improdutivos ÷ ({break_entity} executados + improdutivos). "
        "Média O.S./técnico = O.S. executadas ÷ técnicos com rota. "
        "Projeção = técnicos com rota × média prevista."
    )
    st.caption(f"Fonte: {source_name} · Data selecionada: {selected_date}")


selected_page = st.sidebar.radio(
    "Painel",
    ["Atividades", "Lista de ativos", "Acompanhamento e projeção"],
    horizontal=False,
)
if selected_page == "Lista de ativos":
    render_assets_page()
    st.stop()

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

if selected_page == "Acompanhamento e projeção":
    render_projection_page(activities, contract_column, baixa_column, source_name)
    st.stop()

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

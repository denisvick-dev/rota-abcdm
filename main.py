
from io import BytesIO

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

st.set_page_config(
    page_title="Atividades ABCDM",
    page_icon=":material/assignment:",
    layout="wide",
)


@st.cache_data(show_spinner=False)
def load_activities(contents: bytes) -> pd.DataFrame:
    return pd.read_csv(
        BytesIO(contents),
        encoding="utf-8-sig",
        dtype=str,
        keep_default_na=False,
    )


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

activities = activities[
    ~activities["Status da Atividade"].str.casefold().str.contains(
        "suspens", regex=False
    )
].copy()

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
if search.strip():
    searchable_columns = [
        "Recurso",
        "Endereço",
        "Cidade",
        "Número da WO",
        "Tipo de Atividade.1",
    ]
    matches = filtered[searchable_columns].apply(
        lambda column: column.str.contains(search.strip(), case=False, regex=False)
    )
    filtered = filtered[matches.any(axis=1)]

date_values = [
    value for value in activities["Data"].unique() if value and value.strip()
]
date_caption = f" · {', '.join(date_values)}" if date_values else ""
st.caption(f"Arquivo: {source_name}{date_caption}")

status_values = filtered["Status da Atividade"].str.casefold()
completed_count = int(status_values.str.contains("conclu", regex=False).sum())
pending_count = int(status_values.eq("pendente").sum())
in_route_count = int(status_values.eq("em rota").sum())
total_count = len(filtered)

with st.container(horizontal=True):
    st.metric("Atividades", f"{total_count:,}".replace(",", "."))
    st.metric("Concluídas", f"{completed_count:,}".replace(",", "."))
    st.metric("Pendentes", f"{pending_count:,}".replace(",", "."))
    st.metric("Em rota", f"{in_route_count:,}".replace(",", "."))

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
table_labels = {
    "Recurso": "Técnico",
    "Status da Atividade": "Status",
    "Tipo de Atividade.1": "Tipo de atividade",
    "Número da WO": "Número da O.S.",
}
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

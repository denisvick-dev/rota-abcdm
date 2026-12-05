from io import BytesIO
from math import cos, log2, radians, sqrt

import pandas as pd
import pydeck as pdk
import streamlit as st

from atividades import (
    COMPLETION_COLORS,
    STATUS_COLORS,
    TIME_COLOR,
    add_derived_columns,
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

CHART_ROW_LIMIT = 15
# Fatias da rosca menores que esta fração não recebem o número dentro dela.
PIE_LABEL_MIN_SHARE = 0.04
MAP_HEIGHT = 460
# Largura estimada do mapa na tela, usada apenas para calcular o zoom inicial.
MAP_WIDTH = 980
MAP_MIN_RADIUS = 350
MAP_MAX_RADIUS = 1500
MAP_OUTLINE_COLOR = [38, 39, 48, 255]


@st.cache_data(show_spinner=False)
def load_activities(contents: bytes) -> pd.DataFrame:
    return pd.read_csv(
        BytesIO(contents),
        encoding="utf-8-sig",
        dtype=str,
        keep_default_na=False,
    )


def prepare_activities(activities: pd.DataFrame) -> pd.DataFrame:
    """Limpa as colunas, descarta as OS suspensas e calcula os campos derivados."""
    for column in REQUIRED_COLUMNS:
        activities[column] = activities[column].astype("string").str.strip()

    activities = activities[
        ~activities["Status da Atividade"].str.casefold().str.contains(
            "suspens", regex=False
        )
    ].copy()
    return add_derived_columns(activities)


def filter_activities(
    activities: pd.DataFrame,
    statuses: list[str],
    activity_types: list[str],
    cities: list[str],
    search: str,
) -> pd.DataFrame:
    """Aplica os filtros selecionados na barra lateral."""
    filtered = activities
    if statuses:
        filtered = filtered[filtered["Status da Atividade"].isin(statuses)]
    if activity_types:
        filtered = filtered[filtered["Tipo de Atividade.1"].isin(activity_types)]
    if cities:
        filtered = filtered[filtered["Cidade"].isin(cities)]
    # Sem linhas, a redução linha a linha falha nas colunas de texto do pandas 3.
    if filtered.empty or not search.strip():
        return filtered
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
        tooltip={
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
        },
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
    column_config = summary_column_config("Técnico", width=160)
    column_config["Tipo mais frequente"] = st.column_config.TextColumn(
        "Tipo mais frequente", width=158
    )
    st.dataframe(
        summary_table(summary, "Técnico", ["Tipo mais frequente"]),
        hide_index=True,
        column_config=column_config,
        alt="Resumo de OS, conclusão e tempo de atendimento por técnico",
    )
    st.download_button(
        "Baixar resumo por técnico",
        data=summary_csv(summary, "Técnico", ["Tipo mais frequente"]),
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


def activity_column_config(show_date: bool) -> dict:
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
    return config


def render_activity_list(activities: pd.DataFrame, show_date: bool) -> None:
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
    table_labels = {
        "Recurso": "Técnico",
        "Status da Atividade": "Status",
        "Tipo de Atividade.1": "Tipo de atividade",
        "Número da WO": "Número da O.S.",
    }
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
        column_config=activity_column_config(show_date),
        alt="Atividades filtradas com técnico, status, endereço e horários",
    )
    st.download_button(
        "Baixar atividades filtradas",
        data=activity_table.to_csv(index=False).encode("utf-8-sig"),
        file_name="atividades_abcdm_filtradas.csv",
        mime="text/csv",
        icon=":material/download:",
    )


def main() -> None:
    st.set_page_config(
        page_title="Atividades ABCDM",
        page_icon=":material/assignment:",
        layout="wide",
    )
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

    activities = prepare_activities(activities)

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

    filtered = filter_activities(
        activities, selected_statuses, selected_types, selected_cities, search
    )

    date_values = [
        value for value in activities["Data"].unique() if value and value.strip()
    ]
    date_caption = f" · {', '.join(date_values)}" if date_values else ""
    st.caption(f"Arquivo: {uploaded_file.name}{date_caption}")
    show_date = len(date_values) > 1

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
        overview_tab, technicians_tab, cities_tab = st.tabs(
            ["Visão geral", "Produtividade por técnico", "Desempenho por cidade"]
        )
        with overview_tab:
            render_overview(filtered)
        with technicians_tab:
            render_technicians(filtered)
        with cities_tab:
            render_cities(filtered)

    render_activity_list(filtered, show_date)


if __name__ == "__main__":
    main()

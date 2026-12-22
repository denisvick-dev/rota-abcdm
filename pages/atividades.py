"""Página Atividades: KPIs, abas de detalhe e aba Quebra geral."""

from __future__ import annotations

from typing import Any, Callable, NamedTuple, cast
import pandas as pd
import streamlit as st
from components.componentes import (
    CHART_ROW_LIMIT,
    TOTALE_BLUE,
    TOTALE_NAVY,
    TOTALE_ORANGE,
    TOTALE_PALETTE,
    asset_column_config,
    render_professional_dataframe,
    render_totale_metric_card,
    summary_column_config,
    unlisted_message,
)
from components.graficos import (
    MAP_HEIGHT,
    PIE_LABEL_MIN_SHARE,
    address_map,
    chart_height,
    completion_chart,
    completion_rate,
    coordinate_columns,
    duration_chart,
    mean_duration,
    status_chart,
    timing_help,
)
from services.atividades import (
    ASSET_FLAG_COLUMN,
    ASSET_JOIN_COLUMNS,
    COMPLETION_COLORS,
    NOT_LISTED_LABEL,
    STATUS_COLORS,
    attach_assets,
    break_summary,
    clean_text,
    demand_heatmap,
    distinct_values,
    format_decimal,
    format_duration,
    format_integer,
    format_percent,
    is_present,
    management_report_tables,
    management_workbook,
    most_frequent_type,
    normalize_time,
    prepare_dashboard_orders,
    summarize_by,
    summary_csv,
    summary_table,
    workload_summary,
)
from services.base_diaria import (
    ASSETS_FILE,
    ASSETS_SHEET_URL,
    count_orders,
    count_orders_without_value,
    entity_set,
    find_column,
    load_asset_snapshot,
    normalize_header,
)
from services.volumetria import DEFAULT_DAILY_GOAL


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


from pages.quebra_geral import render_quebra_geral
from services.base_diaria import BaseDiariaPreparada


def render_atividades_page(contexto: BaseDiariaPreparada) -> None:
    """Página Atividades: KPIs do dia e abas Resumo/Detalhe/Quebra geral."""
    filtered = contexto.filtrada
    uploaded_file = contexto.uploaded_file
    report_filters = dict(contexto.selecoes_equipe)

    date_values = [
        value for value in contexto.data["Data"].unique() if value and value.strip()
    ]
    date_caption = f" · {', '.join(date_values)}" if date_values else ""
    st.caption(f"Arquivo: {contexto.source_name}{date_caption}")
    show_date = len(date_values) > 1
    if contexto.contract_column:
        st.caption(f"Contratos vazios removidos: {contexto.contratos_vazios_removidos}")
    else:
        st.warning(
            "O CSV não contém coluna de contrato; "
            "não foi possível remover contratos vazios."
        )
    if not contexto.baixa_column:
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
            render_activity_list(filtered, show_date, contexto.contract_column, contexto.baixa_column)

        with quebra_tab:
            render_quebra_geral(
                filtered,
                contexto.source_name,
                selected_date=", ".join(sorted(date_values)),
            )

"""Painéis de visão do dia absorvidos pela página principal (Main).

Torre de controle, visão geral por status/tipo/duração e lista de
atividades filtradas — extraídos de ``app_pages/atividades.py`` quando
a página de Atividades foi extinta (a navegação ficou em Main,
Volumetria, Quebra Geral e Diário de Bordo).
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from components.componentes import (
    TOTALE_NAVY,
    TOTALE_ORANGE,
    TOTALE_PALETTE,
    render_professional_dataframe,
    render_totale_metric_card,
)
from components.graficos import (
    PIE_LABEL_MIN_SHARE,
)
from services.atividades import (
    STATUS_COLORS,
    clean_text,
    format_integer,
    format_percent,
    is_present,
    normalize_time,
    prepare_dashboard_orders,
    summarize_by,
)
from services.base_diaria import (
    count_orders,
    count_orders_without_value,
    entity_set,
)
from services.volumetria import (
    DEFAULT_DAILY_GOAL,
)

# Meta media diaria historica usada pela torre de controle.
DEFAULT_AVERAGE_GOAL = 5.3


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


def _safe_pct(numerator: float, denominator: float) -> float:
    return float(numerator) / float(denominator) if denominator else 0.0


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
    technicians = len(entity_set(activities, "Recurso")) if "Recurso" in activities.columns else 0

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
    if "Login do Técnico" in activities.columns:
        table_columns.insert(1, "Login do Técnico")
    if contract_column:
        table_columns.append(contract_column)
    if baixa_column:
        table_columns.extend(["_Baixa", "_StatusBaixa"])
    if "Motivo de Fechamento Externo" in activities.columns:
        table_columns.append("Motivo de Fechamento Externo")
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
    table_labels["Login do Técnico"] = "Login"
    table_labels["Motivo de Fechamento Externo"] = "Motivo de fechamento"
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

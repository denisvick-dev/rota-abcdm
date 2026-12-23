"""Página Volumetria: indicadores, comparativo e análises do dia.

Movido de ``app_pages.producao_dia`` quando a volumetria ganhou página
própria (hoje ``pages/2_Volumetria.py``). A regra de cálculo vive em
``services/volumetria.py``.
"""

from __future__ import annotations

from typing import cast
from zipfile import BadZipFile

import pandas as pd
import streamlit as st
from openpyxl.utils.exceptions import (
    InvalidFileException,
)

from components.componentes import (
    _vol_compare_tiles,
    _vol_panel_foot,
    _vol_table_style,
    _vol_target_text,
    render_professional_dataframe,
    render_vol_banner,
    render_vol_diff,
    render_vol_kpi,
    render_vol_panel,
    render_vol_section_header,
    render_vol_table_banner,
)
from services.atividades import (
    format_decimal,
    format_integer,
    format_percent,
)
from services.base_diaria import (
    REQUIRED_COLUMNS,
    add_team_metadata,
    entity_set,
    load_activities,
    load_asset_snapshot,
    prepare_activities,
)
from services.volumetria import (
    PROJECTED_ORDERS_PER_TECHNICIAN,
    _vol_base_label,
    _vol_dominant_value,
    eligible_projection_activities,
    volume_day_orders,
    volume_metrics_for,
    volume_status_frame,
    volumetry_base_table,
    volumetry_equipes_table,
    volumetry_technicians_table,
)


def _date_sort_key(value: str) -> pd.Timestamp:
    parsed = pd.to_datetime(value, format="ISO8601", errors="coerce")
    if pd.isna(parsed):
        parsed = pd.to_datetime(value, dayfirst=True, errors="coerce")
    return parsed if not pd.isna(parsed) else pd.Timestamp.min


def render_volumetria_page(uploaded_file) -> None:
    """Painel de volumetria do dia: indicadores, comparativo e análises."""
    if uploaded_file is None:
        st.info("Carregue um arquivo CSV, XLSX ou XLSM na sidebar para calcular a volumetria.")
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
        key=_date_sort_key,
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
    render_vol_banner(base_label, len(classified_day))

    equipes = volumetry_equipes_table(classified_day, day_orders)
    tecnicos = volumetry_technicians_table(classified_day, day_orders)

    # Padrão Resumo + Detalhe: o Resumo concentra indicadores e comparativo;
    # o Detalhe empilha os detalhamentos sem seletor.
    resumo_tab, detalhe_tab = st.tabs(
        [
            ":material/analytics: Resumo",
            ":material/groups: Detalhe",
        ]
    )
    with resumo_tab:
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

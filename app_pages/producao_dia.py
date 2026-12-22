"""Página Produção do dia: projeção da rota e volumetria em Resumo/Detalhe."""

from __future__ import annotations

import base64
from html import escape
from io import BytesIO
from pathlib import Path
from typing import cast
from urllib.parse import urlencode, urlparse
from zipfile import BadZipFile

import pandas as pd
import streamlit as st
from matplotlib import font_manager
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.font_manager import FontProperties
from matplotlib.patches import FancyBboxPatch
from openpyxl.utils.exceptions import InvalidFileException

from components.componentes import (
    _vol_compare_tiles,
    _vol_panel_foot,
    _vol_table_style,
    _vol_target_text,
    render_cabecalho_pagina,
    render_professional_dataframe,
    render_totale_break_card,
    render_totale_metric_card,
    render_totale_overview_bar,
    render_vol_banner,
    render_vol_diff,
    render_vol_kpi,
    render_vol_panel,
    render_vol_section_header,
    render_vol_table_banner,
)
from services.atividades import (
    break_rate,
    clean_text,
    format_decimal,
    format_integer,
    format_percent,
    is_present,
)
from services.base_diaria import (
    REQUIRED_COLUMNS,
    add_team_metadata,
    count_orders,
    entity_set,
    find_column,
    load_activities,
    load_asset_snapshot,
    normalize_header,
    prepare_activities,
    technician_monitor_lookup,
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

DASHBOARD_PUBLIC_URL = "https://rota-abcdm.streamlit.app/"


REPORT_FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"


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


def render_volumetria_page(uploaded_file, resumo_tab=None, detalhe_tab=None) -> None:
    """Exibe o painel de volumetria do dia: indicadores, comparativo e análises."""
    abas_externas = resumo_tab is not None and detalhe_tab is not None
    if not abas_externas:
        render_cabecalho_pagina(
            "Volumetria",
            "Volumes, status e comparativo das O.S. do dia.",
        )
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


def render_producao_page(contexto) -> None:
    """Produção do dia: projeção da rota + volumetria nas abas Resumo/Detalhe."""
    uploaded_file = contexto.uploaded_file
    activities = contexto.filtrada
    contract_column = contexto.contract_column
    baixa_column = contexto.baixa_column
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

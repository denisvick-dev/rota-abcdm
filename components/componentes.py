"""Componentes visuais do portal ABCDM (cards, banners e tabelas)."""

from __future__ import annotations

from html import escape
from pathlib import Path
from typing import Any, Callable

import pandas as pd
import streamlit as st

from services.atividades import (
    ASSET_FLAG_COLUMN,
    STATUS_COLORS,
    format_decimal,
    format_integer,
    format_percent,
)
from services.volumetria import (
    _VOL_EXEC_GOOD_PCT,
    VOL_EXECUTION_TARGET,
    _vol_parse_number,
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


CHART_ROW_LIMIT = 15


TOTALE_NAVY = "#012869"


TOTALE_ORANGE = "#F37C04"


TOTALE_BLUE = "#0A48AA"


TOTALE_PALETTE = [TOTALE_NAVY, TOTALE_ORANGE, TOTALE_BLUE, "#047857", "#64748B"]


UNLISTED_NAME_LIMIT = 10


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


def injetar_style_css() -> None:
    """Carrega o ``style.css`` da raiz (base visual do Monitoria) na página."""
    caminho = Path(__file__).resolve().parent.parent / "style.css"
    if caminho.is_file():
        st.markdown(
            f"<style>{caminho.read_text(encoding='utf-8')}</style>",
            unsafe_allow_html=True,
        )

def render_cabecalho_pagina(
    titulo: str,
    subtitulo: str | None = None,
    eyebrow: str = "TOTALE · Painel ABCDM",
) -> None:
    """Cabeçalho corporativo padrão das páginas (olho, título, subtítulo, divisor)."""
    subtitulo_html = (
        f'<p class="totale-page-subtitle">{escape(subtitulo)}</p>' if subtitulo else ""
    )
    st.markdown(
        f"""
        <header class="totale-page-header">
          <div class="totale-page-eyebrow">{escape(eyebrow)}</div>
          <h1 class="totale-page-title">{escape(titulo)}</h1>
          {subtitulo_html}
        </header>
        """,
        unsafe_allow_html=True,
    )


def render_titulo_secao(titulo: str, descricao: str | None = None) -> None:
    """Título de seção corporativo (substitui headers soltos/numerados)."""
    descricao_html = (
        f'<p class="totale-section-desc">{escape(descricao)}</p>' if descricao else ""
    )
    st.markdown(
        f"""
        <div class="totale-section-header">
          <h2>{escape(titulo)}</h2>
          {descricao_html}
        </div>
        """,
        unsafe_allow_html=True,
    )

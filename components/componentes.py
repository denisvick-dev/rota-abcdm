"""Componentes visuais do portal ABCDM (cards, banners e tabelas)."""

from __future__ import annotations

from functools import lru_cache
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

# Tipografia unica corporativa (Manrope / Inter / JetBrains Mono); as
# variaveis --portal-*-font ficam em style.css.
GOOGLE_FONTS_URL = (
    "https://fonts.googleapis.com/css2?"
    "family=Manrope:wght@400;500;600;700;800"
    "&family=Inter:wght@400;500;600;700"
    "&family=JetBrains+Mono:wght@400;500;600;700&display=swap"
)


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

    # Colunas numeradas com tom proprio (valor > 0 ganha destaque; 0 esmaece,
    # exceto improdutivas/avaliadas, tratadas logo abaixo).
    _TONS_NUMERICOS = {
        "OS": ("#EEF4FF", "#0B3B8F"), "O.S. total": ("#EEF4FF", "#0B3B8F"),
        "Total": ("#EEF4FF", "#0B3B8F"), "Técnicos": ("#EEF4FF", "#0B3B8F"),
        "Cidades": ("#EEF4FF", "#0B3B8F"), "Dias analisados": ("#EEF4FF", "#0B3B8F"),
        "Concluída": ("#EDF7F2", "#166534"), "O.S. executadas": ("#EDF7F2", "#166534"),
        "Executadas": ("#EDF7F2", "#166534"), "Executadas/dia": ("#EDF7F2", "#166534"),
        "Pendente": ("#FFF7ED", "#C2410C"), "O.S. pendentes": ("#FFF7ED", "#C2410C"),
        "Em rota": ("#EFF6FF", "#1D4ED8"),
        "Outros": ("#F8FAFC", "#475569"),
        "Dias de carga alta": ("#FFF1E8", "#C2410C"),
        "Dias de carga baixa": ("#EEF4FF", "#1D4ED8"),
        "Tempo médio (min)": ("#FFF7ED", "#9A3412"), "Tempo mediano (min)": ("#FFF7ED", "#9A3412"),
        "Horas em atendimento": ("#FFF7ED", "#9A3412"), "Tempo médio": ("#FFF7ED", "#9A3412"),
        "Horas": ("#FFF7ED", "#9A3412"),
    }
    if column in _TONS_NUMERICOS:
        if numeric_value is not None and numeric_value > 0:
            bg, fg = _TONS_NUMERICOS[column]
            return style(bg, fg, 700)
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


@lru_cache(maxsize=1)
def _ler_style_css() -> str:
    caminho = Path(__file__).resolve().parent.parent / "style.css"
    return caminho.read_text(encoding="utf-8") if caminho.is_file() else ""


def injetar_style_css() -> None:
    """Carrega fontes corporativas + ``style.css`` (design system unico)."""
    st.markdown(
        f'<link rel="preconnect" href="https://fonts.googleapis.com">'
        f'<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
        f'<link href="{GOOGLE_FONTS_URL}" rel="stylesheet">',
        unsafe_allow_html=True,
    )
    css = _ler_style_css()
    if css:
        st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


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

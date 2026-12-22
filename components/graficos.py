"""Construção de gráficos e mapas dos painéis (specs ECharts/PyDeck)."""

from __future__ import annotations

from html import escape
from math import cos, log2, radians, sqrt
import re
from typing import Any, Callable, NamedTuple, cast
import pandas as pd
import pydeck as pdk
from components.componentes import TOTALE_PALETTE
from services.atividades import (
    COMPLETION_COLORS,
    STATUS_COLORS,
    TIME_COLOR,
    clean_text,
    completion_color,
    format_integer,
    is_present,
    prepare_dashboard_orders,
    status_groups,
)
from services.base_diaria import (
    count_orders,
    find_column,
    normalize_header,
)


PIE_LABEL_MIN_SHARE = 0.04


MAP_HEIGHT = 460


MAP_WIDTH = 980


MAP_OUTLINE_COLOR = [38, 39, 48, 255]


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
        "color": TOTALE_PALETTE,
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
        "color": TOTALE_PALETTE,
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
        "color": TOTALE_PALETTE,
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
    """Zoom que enquadra os pontos do mapa, com folga ao redor."""
    latitude_fraction = max(latitude_span, 0.01) / 360 / cos(radians(latitude))
    longitude_fraction = max(longitude_span, 0.01) / 360
    # O deck.gl mede o mundo em blocos de 512 px: cada zoom dobra esse tamanho.
    zoom_latitude = log2(0.75 * MAP_HEIGHT / (latitude_fraction * 512))
    zoom_longitude = log2(0.75 * MAP_WIDTH / (longitude_fraction * 512))
    return max(4.0, min(16.5, zoom_latitude, zoom_longitude))


def coordinate_columns(columns: list[str]) -> tuple[str | None, str | None]:
    """Encontra colunas de latitude/longitude com nomes PT ou EN comuns."""
    latitude_tokens = {"lat", "latitude", "latitud"}
    longitude_tokens = {"lon", "lng", "long", "longitude", "longitud"}
    coordinate_context = {"coord", "coordenada", "coordinate", "gps"}
    latitude_column = None
    longitude_column = None
    for column in columns:
        tokens = set(re.findall(r"[a-z0-9]+", normalize_header(str(column))))
        is_coordinate_pair = bool(tokens & coordinate_context)
        if latitude_column is None and (
            tokens & latitude_tokens or (is_coordinate_pair and "y" in tokens)
        ):
            latitude_column = column
        if longitude_column is None and (
            tokens & longitude_tokens or (is_coordinate_pair and "x" in tokens)
        ):
            longitude_column = column
    return latitude_column, longitude_column


def address_map(
    activities: pd.DataFrame,
    latitude_column: str,
    longitude_column: str,
) -> tuple[pdk.Deck | None, int]:
    """Mapa de pontos por endereço, com volume e conclusão da rota."""
    address_column = find_column(list(activities.columns), "Endereço")
    if address_column is None:
        return None, 0

    located = activities.copy()
    located["_latitude"] = pd.to_numeric(
        clean_text(located[latitude_column]).str.replace(",", ".", regex=False),
        errors="coerce",
    )
    located["_longitude"] = pd.to_numeric(
        clean_text(located[longitude_column]).str.replace(",", ".", regex=False),
        errors="coerce",
    )
    addresses = clean_text(located[address_column])
    has_address = is_present(addresses)
    valid_coordinates = (
        located["_latitude"].between(-90, 90)
        & located["_longitude"].between(-180, 180)
    )
    valid_rows = has_address & valid_coordinates
    missing_coordinates = int((has_address & ~valid_coordinates).sum())
    located = located.loc[valid_rows].copy()
    if located.empty:
        return None, missing_coordinates
    located = prepare_dashboard_orders(located)
    if located.empty:
        return None, missing_coordinates

    address_key = address_column
    group_columns = [address_key, "Cidade", "_latitude", "_longitude"]
    records: list[dict[str, object]] = []
    for (address, city, latitude, longitude), group in located.groupby(
        group_columns, sort=False, dropna=False
    ):
        total = count_orders(group)
        completed = count_orders(
            group,
            group["Grupo de status"].eq("Concluída"),
        )
        completion = completed / total if total else 0.0
        technicians = escape(", ".join(group["_EquipeTecnico"].drop_duplicates()))
        monitors = escape(", ".join(group["_EquipeMonitor"].drop_duplicates()))
        records.append(
            {
                "endereco": escape(str(address)),
                "cidade": escape(str(city)),
                "tecnico": technicians,
                "monitor": monitors,
                "total": total,
                "conclusao": completion,
                "latitude": float(cast(Any, latitude)),
                "longitude": float(cast(Any, longitude)),
            }
        )

    points = pd.DataFrame(records)
    if points.empty:
        return None, missing_coordinates
    largest = max(int(points["total"].max()), 1)
    points["total_texto"] = points["total"].map(format_integer)
    points["raio"] = 45 + (260 - 45) * (points["total"] / largest).map(sqrt)
    points["cor"] = [completion_color(rate) + [205] for rate in points["conclusao"]]

    latitude = float(points["latitude"].min() + points["latitude"].max()) / 2
    longitude = float(points["longitude"].min() + points["longitude"].max()) / 2
    zoom = fit_zoom(
        float(points["latitude"].max() - points["latitude"].min()),
        float(points["longitude"].max() - points["longitude"].min()),
        latitude,
    )
    circles = pdk.Layer(
        "ScatterplotLayer",
        data=points,
        get_position="[longitude, latitude]",
        get_radius="raio",
        get_fill_color="cor",
        get_line_color=MAP_OUTLINE_COLOR,
        radius_min_pixels=5,
        line_width_min_pixels=1,
        stroked=True,
        filled=True,
        pickable=True,
        auto_highlight=True,
        highlight_color=[255, 255, 255, 70],
    )
    deck = pdk.Deck(
        layers=[circles],
        initial_view_state=pdk.ViewState(
            latitude=latitude, longitude=longitude, zoom=zoom, pitch=0
        ),
        map_provider="carto",
        map_style="light",
        tooltip=cast(Any, {
            "html": (
                "<b>{endereco}</b><br>{cidade}<br>Técnico: {tecnico}<br>"
                "Monitor: {monitor}<br>O.S.: {total_texto}"
            ),
            "style": {
                "backgroundColor": "#012869",
                "color": "#FFFFFF",
                "fontSize": "13px",
                "padding": "8px 10px",
            },
        }),
    )
    return deck, missing_coordinates

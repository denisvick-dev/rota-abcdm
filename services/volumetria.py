"""Cálculos de volumetria do dia (contagens, métricas e tabelas)."""

from __future__ import annotations

import pandas as pd

from services.atividades import (
    clean_text,
    format_decimal,
    format_percent,
    is_present,
)
from services.base_diaria import (
    count_orders,
    entity_set,
    find_column,
    normalize_header,
)

PROJECTED_ORDERS_PER_TECHNICIAN = 7


VOL_EXECUTION_TARGET = 0.80


_VOL_EXEC_GOOD_PCT = 73.0


def eligible_projection_activities(activities: pd.DataFrame) -> pd.DataFrame:
    """Remove retornos, cancelamentos e atividades suspensas da volumetria."""
    status_key = activities["Status da Atividade"].map(normalize_header)
    os_type_column = find_column(list(activities.columns), "Tipo de OS")
    os_type_key = (
        activities[os_type_column].map(normalize_header)
        if os_type_column
        else pd.Series("", index=activities.index, dtype="string")
    )
    excluded = status_key.map(
        lambda value: isinstance(value, str)
        and any(
            marker in value
            for marker in ("cancel", "retorn", "suspens", "nao conclu")
        )
    ) | os_type_key.isin({"cancelado", "saiu do toa", "retorno"})
    return activities.loc[~excluded].copy()


def volume_counts(
    frame: pd.DataFrame, contract_column: str | None
) -> dict[str, int]:
    """Métricas observadas e estimadas com base no número de técnicos do upload."""
    if "Total" in frame.columns:
        # Aba Base: O.S. = Σ Total (Contratos continua sendo o distinto de Contrato*).
        order_count = int(
            pd.to_numeric(frame["Total"], errors="coerce").fillna(0).clip(lower=0).sum()
        )
    else:
        order_count = len(entity_set(frame, "Número da WO"))
    technician_count = len(entity_set(frame, "Recurso"))
    contract_count = (
        len(entity_set(frame, contract_column)) if contract_column else 0
    )
    projected_orders = technician_count * PROJECTED_ORDERS_PER_TECHNICIAN
    orders_per_contract = contract_count / order_count if order_count else 0
    return {
        "Técnicos": technician_count,
        "Contratos": contract_count,
        "Total de tarefas": order_count,
        "Projeção contratos": round(projected_orders * orders_per_contract),
        "Projeção total de tarefas": projected_orders,
    }


def volume_status_frame(day: pd.DataFrame) -> pd.DataFrame:
    """Classifica cada registro do dia como executado, improdutivo ou pendente."""
    data = day.copy()
    status_key = data["Status da Atividade"].map(normalize_header)
    os_type_column = find_column(list(data.columns), "Tipo de OS")
    os_type_key = (
        data[os_type_column].map(normalize_header)
        if os_type_column
        else pd.Series("", index=data.index, dtype="string")
    )
    baixa_key = (
        data["_StatusBaixa"].map(normalize_header)
        if "_StatusBaixa" in data.columns
        else pd.Series("", index=data.index, dtype="string")
    )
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
    data["_ResultadoVol"] = "Pendente"
    data.loc[data["_Improdutiva"], "_ResultadoVol"] = "Não executada"
    data.loc[data["_Executada"], "_ResultadoVol"] = "Executada"
    return data


def volume_day_orders(classified_day: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por O.S. do dia, com prioridade executada > improdutiva > pendente."""
    orders = classified_day.assign(
        _VolPrioridade=classified_day["_Executada"].astype(int) * 2
        + classified_day["_Improdutiva"].astype(int)
    )
    orders = orders.sort_values("_VolPrioridade", ascending=False, kind="stable")
    orders = orders.drop_duplicates("Número da WO", keep="first")
    orders = orders.drop(columns="_VolPrioridade")
    work_orders = clean_text(orders["Número da WO"])
    return orders.loc[is_present(work_orders)].copy()


def volume_metrics_for(orders: pd.DataFrame, technicians: int) -> dict[str, float]:
    """Indicadores do painel de volumetria para um recorte de O.S. e técnicos.

    A projeção final extrapola a taxa de execução atual (executadas sobre
    baixadas) para todas as O.S. alocadas do recorte.
    """
    if {"Total", "Improdutivo", "_Executada"}.issubset(orders.columns):
        # Aba Base: calcula a quebra só sobre tarefas já avaliadas.
        totais = pd.to_numeric(orders["Total"], errors="coerce").fillna(0).clip(lower=0)
        improdutivos = (
            pd.to_numeric(orders["Improdutivo"], errors="coerce")
            .fillna(0)
            .clip(lower=0)
        )
        improdutivos = improdutivos.where(improdutivos <= totais, totais)
        if "_Pendente" in orders.columns:
            improdutivos = improdutivos.where(~orders["_Pendente"], 0)
        total = int(totais.sum())
        unproductive = int(improdutivos.sum())
        executed = int(((totais - improdutivos).where(orders["_Executada"], 0)).sum())
        pending = max(total - executed - unproductive, 0)
        decided = executed + unproductive
        exec_rate = executed / decided if decided else 0.0
        break_rate_value = unproductive / decided if decided else 0.0
    else:
        total = count_orders(orders)
        executed = count_orders(orders, orders["_Executada"])
        unproductive = count_orders(orders, orders["_Improdutiva"])
        pending = count_orders(orders, orders["_Pendente"])
        decided = executed + unproductive
        exec_rate = executed / decided if decided else 0.0
        break_rate_value = unproductive / decided if decided else 0.0
    projection = round(total * exec_rate)
    return {
        "total": total,
        "executed": executed,
        "unproductive": unproductive,
        "pending": pending,
        "decided": decided,
        "exec_rate": exec_rate,
        "break_rate": break_rate_value,
        "projection": projection,
        "technicians": technicians,
        "orders_per_tech": total / technicians if technicians else 0.0,
        "exec_per_tech": executed / technicians if technicians else 0.0,
        "unproductive_per_tech": unproductive / technicians if technicians else 0.0,
        "pending_per_tech": pending / technicians if technicians else 0.0,
        "projection_per_tech": projection / technicians if technicians else 0.0,
    }


def _vol_dominant_value(frame: pd.DataFrame, column: str) -> str:
    """Valor mais comum preenchido de uma coluna do recorte."""
    if column not in frame.columns or frame.empty:
        return ""
    values = clean_text(frame[column])
    values = values[is_present(values)]
    if values.empty:
        return ""
    return str(values.mode(dropna=True).iloc[0])


def _vol_base_label(base_value: object) -> str:
    """Rótulo curto da região da base (NET-ABCDM → ABCDM)."""
    value = str(base_value or "").strip()
    upper = value.upper()
    for prefix in ("NET-", "NET ", "VT-"):
        if upper.startswith(prefix):
            value = value[len(prefix) :].strip()
            break
    return value or "ABCDM"


def _vol_parse_number(value: object) -> float | None:
    """Lê números exibidos nas tabelas (aceita 1.234,5 e 73,2%)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().rstrip("%")
    if not text:
        return None
    try:
        return float(text.replace(".", "").replace(",", "."))
    except ValueError:
        return None


VOL_TEAM_COLUMNS = [
    "Região",
    "Monitor",
    "Executadas",
    "Não Exec.",
    "Pendentes",
    "Baixadas",
    "Total Alocado",
    "Taxa Exec.",
    "Taxa Quebra",
    "Projeção",
    "Técnicos",
    "OS/Técnico",
    "Exec/Técnico",
]


VOL_TECHNICIAN_COLUMNS = [
    "Região",
    "Técnico",
    "Monitor",
    "Executadas",
    "Não Exec.",
    "Pendentes",
    "Baixadas",
    "Total Alocado",
    "Taxa Exec.",
    "Taxa Quebra",
    "Projeção",
    "OS/Técnico",
    "Exec/Técnico",
    "% da Meta",
]


def _vol_team_row(region: str, name: str, metrics: dict[str, float]) -> dict[str, object]:
    """Linha da tabela de volumetria com valores formatados no padrão brasileiro."""
    return {
        "Região": region or "—",
        "Monitor": name,
        "Executadas": metrics["executed"],
        "Não Exec.": metrics["unproductive"],
        "Pendentes": metrics["pending"],
        "Baixadas": metrics["decided"],
        "Total Alocado": metrics["total"],
        "Taxa Exec.": format_percent(metrics["exec_rate"]),
        "Taxa Quebra": format_percent(metrics["break_rate"]),
        "Projeção": metrics["projection"],
        "Técnicos": metrics["technicians"],
        "OS/Técnico": format_decimal(metrics["orders_per_tech"]),
        "Exec/Técnico": format_decimal(metrics["exec_per_tech"]),
    }


def volumetry_equipes_table(
    classified_day: pd.DataFrame, day_orders: pd.DataFrame
) -> pd.DataFrame:
    """Volumetria consolidada por monitor, com a linha TOTAL GERAL ao final."""
    technicians_by_monitor = {
        monitor: len(entity_set(group, "Recurso"))
        for monitor, group in classified_day.groupby(
            "_EquipeMonitor", dropna=False, sort=False
        )
    }
    rows: list[dict[str, object]] = []
    for monitor, group in day_orders.groupby("_EquipeMonitor", dropna=False, sort=False):
        metrics = volume_metrics_for(group, technicians_by_monitor.get(monitor, 0))
        rows.append(
            _vol_team_row(
                _vol_base_label(_vol_dominant_value(group, "_EquipeBase")),
                str(monitor),
                metrics,
            )
        )
    if not rows:
        return pd.DataFrame(columns=VOL_TEAM_COLUMNS)
    rows.sort(key=lambda row: (-int(row["Total Alocado"]), str(row["Monitor"])))
    overall = volume_metrics_for(day_orders, len(entity_set(classified_day, "Recurso")))
    rows.append(_vol_team_row("", "TOTAL GERAL", overall))
    return pd.DataFrame(rows, columns=VOL_TEAM_COLUMNS)


def _vol_technician_row(
    region: str, technician: str, monitor: str, metrics: dict[str, float]
) -> dict[str, object]:
    """Linha da tabela de volumetria por técnico."""
    goal_share = (
        metrics["exec_per_tech"] / PROJECTED_ORDERS_PER_TECHNICIAN
        if PROJECTED_ORDERS_PER_TECHNICIAN
        else 0.0
    )
    return {
        "Região": region or "—",
        "Técnico": technician,
        "Monitor": monitor or "—",
        "Executadas": metrics["executed"],
        "Não Exec.": metrics["unproductive"],
        "Pendentes": metrics["pending"],
        "Baixadas": metrics["decided"],
        "Total Alocado": metrics["total"],
        "Taxa Exec.": format_percent(metrics["exec_rate"]),
        "Taxa Quebra": format_percent(metrics["break_rate"]),
        "Projeção": metrics["projection"],
        "OS/Técnico": format_decimal(metrics["orders_per_tech"]),
        "Exec/Técnico": format_decimal(metrics["exec_per_tech"]),
        "% da Meta": format_percent(goal_share),
    }


def volumetry_technicians_table(
    classified_day: pd.DataFrame, day_orders: pd.DataFrame
) -> pd.DataFrame:
    """Volumetria por técnico com monitor vinculado e linha TOTAL GERAL."""
    rows: list[dict[str, object]] = []
    for technician, group in day_orders.groupby("_EquipeTecnico", dropna=False, sort=False):
        metrics = volume_metrics_for(group, 1)
        rows.append(
            _vol_technician_row(
                _vol_base_label(_vol_dominant_value(group, "_EquipeBase")),
                str(technician),
                _vol_dominant_value(group, "_EquipeMonitor"),
                metrics,
            )
        )
    if not rows:
        return pd.DataFrame(columns=VOL_TECHNICIAN_COLUMNS)
    rows.sort(key=lambda row: (-int(row["Total Alocado"]), str(row["Técnico"])))
    overall = volume_metrics_for(day_orders, len(entity_set(classified_day, "Recurso")))
    rows.append(_vol_technician_row("", "TOTAL GERAL", "", overall))
    return pd.DataFrame(rows, columns=VOL_TECHNICIAN_COLUMNS)


def volumetry_base_table(
    classified_day: pd.DataFrame, contract_column: str | None
) -> pd.DataFrame:
    """Base do dia consolidada em colunas amigáveis para consulta e exportação."""
    selected_columns = [
        "Número da WO",
        "Recurso",
        "_EquipeMonitor",
        "_EquipeBase",
        "Status da Atividade",
    ]
    if contract_column:
        selected_columns.insert(1, contract_column)
    if "_Baixa" in classified_day.columns:
        selected_columns.append("_Baixa")
    selected_columns.extend(
        column for column in ("Cidade", "Endereço", "Início", "Fim") if column in classified_day.columns
    )
    selected_columns.append("_ResultadoVol")

    table = classified_day[selected_columns].copy()
    rename = {
        "Número da WO": "O.S.",
        "Recurso": "Técnico",
        "_EquipeMonitor": "Monitor",
        "_EquipeBase": "Região",
        "Status da Atividade": "Status",
        "_Baixa": "Situação da baixa",
        "_ResultadoVol": "Resultado",
    }
    if contract_column:
        rename[contract_column] = "Contrato"
    table = table.rename(columns=rename)
    table["Região"] = clean_text(table["Região"]).map(_vol_base_label)
    table = table.sort_values(["Técnico", "O.S."], kind="stable")
    return table.reset_index(drop=True)


DEFAULT_DAILY_GOAL = PROJECTED_ORDERS_PER_TECHNICIAN

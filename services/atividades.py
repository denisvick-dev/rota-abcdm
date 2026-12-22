"""Tratamento dos dados das atividades exibidas nos painéis da rota ABCDM."""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from io import BytesIO
from typing import Any, NamedTuple, cast

import pandas as pd
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

STATUS_GROUPS = ("Concluída", "Pendente", "Em rota", "Outros")

# Cores Totale nos principais estados; cinza mantém contraste para categorias residuais.
STATUS_COLORS = {
    "Concluída": "#012869",
    "Pendente": "#F37C04",
    "Em rota": "#0A48AA",
    "Outros": "#64748B",
}
COMPLETION_COLORS = ("#FDE7D0", "#F37C04", "#012869")
TIME_COLOR = "#F37C04"

SUMMARY_COLUMNS = (
    "Total",
    *STATUS_GROUPS,
    "Conclusão",
    "Tempo médio (min)",
    "Tempo mediano (min)",
    "Horas em atendimento",
    "OS com horário",
)

# Colunas da lista de ativos que entram no resumo por técnico.
ASSET_JOIN_COLUMNS = ("RE", "Login", "Monitor", "Base", "Situação")
ASSET_FLAG_COLUMN = "Lista de ativos"
LISTED_LABEL = "Na lista"
NOT_LISTED_LABEL = "Fora da lista"
MISSING_ASSET_VALUE = "—"

EMPTY_VALUES = frozenset({"", "nan", "none", "null", "<na>"})


def clean_text(series: pd.Series) -> pd.Series:
    """Normaliza valores textuais: string do pandas, sem espaços nas pontas."""
    return series.astype("string").str.strip()


def is_missing(series: pd.Series) -> pd.Series:
    """Verdadeiro para valores vazios ou sentinelas (nan/none/null/<na>)."""
    cleaned = clean_text(series)
    return cleaned.isna() | cleaned.str.casefold().isin(EMPTY_VALUES)


def is_present(series: pd.Series) -> pd.Series:
    """Verdadeiro quando há conteúdo útil (não vazio e não sentinela)."""
    return ~is_missing(series)

MINUTES_PER_DAY = 24 * 60
MAX_OVERNIGHT_MINUTES = 12 * 60

# Aceita "HH:MM", "HH:MM:SS" e horários precedidos de data ("05/12/2026 08:30").
_TIME_PATTERN = re.compile(
    r"^\s*(?:\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}\s+)?(\d{1,2}):(\d{2})"
)
_STATE_SUFFIX = re.compile(r"\s*[-/]\s*SP\s*$", flags=re.IGNORECASE)

# Centro aproximado das cidades onde a base costuma atuar. Para incluir uma
# nova cidade, basta acrescentar uma linha com a latitude e a longitude.
_CITY_COORDINATES = {
    # ABCDM
    "Santo André": (-23.6639, -46.5383),
    "São Bernardo do Campo": (-23.6914, -46.5646),
    "São Caetano do Sul": (-23.6229, -46.5548),
    "Diadema": (-23.6859, -46.6208),
    "Mauá": (-23.6678, -46.4614),
    # Demais cidades da Grande São Paulo
    "São Paulo": (-23.5505, -46.6333),
    "Rio Grande da Serra": (-23.7453, -46.3986),
    "Ribeirão Pires": (-23.7111, -46.4131),
    "Osasco": (-23.5325, -46.7917),
    "Guarulhos": (-23.4543, -46.5337),
    "Barueri": (-23.5114, -46.8761),
    "Carapicuíba": (-23.5225, -46.8356),
    "Cotia": (-23.6039, -46.8389),
    "Itapevi": (-23.5489, -46.9342),
    "Jandira": (-23.5275, -46.9022),
    "Taboão da Serra": (-23.6261, -46.7917),
    "Embu das Artes": (-23.6494, -46.8525),
    "Itapecerica da Serra": (-23.7167, -46.8572),
    "Embu-Guaçu": (-23.8317, -46.8136),
    "São Lourenço da Serra": (-23.8500, -46.9400),
    "Vargem Grande Paulista": (-23.6031, -47.0261),
    "Santana de Parnaíba": (-23.4442, -46.9178),
    "Cajamar": (-23.3056, -46.8778),
    "Caieiras": (-23.3642, -46.7406),
    "Franco da Rocha": (-23.3228, -46.7269),
    "Francisco Morato": (-23.2817, -46.7450),
    "Mairiporã": (-23.3186, -46.5867),
    "Ferraz de Vasconcelos": (-23.5403, -46.3686),
    "Poá": (-23.5281, -46.3447),
    "Suzano": (-23.5425, -46.3108),
    "Mogi das Cruzes": (-23.5228, -46.1883),
    "Itaquaquecetuba": (-23.4864, -46.3486),
    "Arujá": (-23.3961, -46.3208),
    "Santa Isabel": (-23.3156, -46.2214),
    "Guararema": (-23.4153, -46.0350),
    "Biritiba Mirim": (-23.5722, -46.0386),
    "Salesópolis": (-23.5322, -45.8458),
    "Nazaré Paulista": (-23.1811, -46.3950),
    "Pirapora do Bom Jesus": (-23.3972, -46.9989),
    "Jarinu": (-23.1011, -46.7283),
    "Campo Limpo Paulista": (-23.2064, -46.7844),
    "Várzea Paulista": (-23.2114, -46.8281),
    "Jundiaí": (-23.1857, -46.8978),
    # Baixada Santista e interior
    "Santos": (-23.9608, -46.3336),
    "São Vicente": (-23.9631, -46.3919),
    "Praia Grande": (-24.0058, -46.4028),
    "Cubatão": (-23.8917, -46.4250),
    "Campinas": (-22.9099, -47.0626),
}


def normalize_city(name: str) -> str:
    """Reduz o nome da cidade a uma chave sem acento, caixa alta e pontuação."""
    without_state = _STATE_SUFFIX.sub("", name.strip())
    ascii_name = unicodedata.normalize("NFKD", without_state)
    ascii_name = ascii_name.encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Z0-9]", "", ascii_name.upper())


CITY_COORDINATES = {
    normalize_city(name): coordinates for name, coordinates in _CITY_COORDINATES.items()
}


def city_coordinates(name: str) -> tuple[float, float] | None:
    """Latitude e longitude do centro da cidade, ou None quando desconhecida."""
    return CITY_COORDINATES.get(normalize_city(name))


def normalize_person(value: str) -> str:
    """Reduz um nome, login ou RE a uma chave de comparação.

    Ignora acento, caixa, pontuação e espaços repetidos, para reconhecer o
    mesmo técnico mesmo com pequenas diferenças de digitação entre os arquivos.
    """
    ascii_value = unicodedata.normalize("NFKD", str(value).strip())
    ascii_value = ascii_value.encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Z0-9]+", " ", ascii_value.upper()).strip()


class AssetIndex(NamedTuple):
    """Cadastros da lista de ativos indexados por nome, login e RE."""

    by_name: dict[str, dict[str, str]]
    by_login: dict[str, dict[str, str]]
    by_re: dict[str, dict[str, str]]

    def lookup(self, value: str) -> dict[str, str] | None:
        """Cadastro que corresponde ao nome, login ou RE informado."""
        key = normalize_person(value)
        if not key:
            return None
        for index in (self.by_name, self.by_login, self.by_re):
            if key in index:
                return index[key]
        return None


def build_asset_index(assets: pd.DataFrame) -> AssetIndex:
    """Indexa a lista de ativos, deixando os cadastros ativos em primeiro lugar."""
    records = assets.copy()
    for column in ("Técnico", *ASSET_JOIN_COLUMNS):
        if column in records.columns:
            records[column] = clean_text(records[column])
        else:
            records[column] = pd.Series("", index=records.index, dtype="string")
    # O mesmo nome pode aparecer mais de uma vez; o cadastro ativo prevalece.
    situation = clean_text(records["Situação"]) if "Situação" in records.columns else pd.Series("", index=records.index, dtype="string")
    priority = situation.map(normalize_person).ne("ATIVO").astype(int)
    records = records.iloc[priority.argsort(kind="stable")]

    def index_by(column: str) -> dict[str, dict[str, str]]:
        index: dict[str, dict[str, str]] = {}
        if column not in records.columns:
            return index
        keys = records[column].map(normalize_person)
        for key, record in zip(keys, records.to_dict("records")):
            if key and key not in index:
                index[key] = cast(dict[str, str], record)
        return index

    return AssetIndex(index_by("Técnico"), index_by("Login"), index_by("RE"))


def attach_assets(
    summary: pd.DataFrame,
    assets: pd.DataFrame | None,
    login_column: str | None = None,
) -> pd.DataFrame:
    """Junta os dados cadastrais; o login informado tem prioridade no vínculo.

    Quando há login no resumo, o vínculo usa `Login` da lista de ativos para
    evitar cruzar homônimos. Só recorre a nome e RE quando o login está vazio,
    mantendo compatibilidade com bases antigas sem a coluna de login.
    """
    if assets is None:
        return summary

    index = build_asset_index(assets)
    enriched = summary.copy()
    if enriched.empty:
        for column in ASSET_JOIN_COLUMNS:
            enriched[column] = pd.Series(dtype="string")
        enriched[ASSET_FLAG_COLUMN] = pd.Series(dtype="string")
        return enriched

    technicians = (
        clean_text(enriched["Técnico"])
        if "Técnico" in enriched.columns
        else pd.Series("", index=enriched.index, dtype="string")
    )
    if login_column and login_column in enriched.columns:
        login_values = clean_text(enriched[login_column])
    else:
        login_values = pd.Series("", index=enriched.index, dtype="string")

    records: list[dict[str, str] | None] = []
    for technician, raw_login in zip(technicians, login_values):
        login_key = normalize_person(raw_login)
        if login_key:
            records.append(index.by_login.get(login_key))
        else:
            records.append(index.lookup(str(technician)))

    for column in ASSET_JOIN_COLUMNS:
        enriched[column] = pd.array(
            [record[column] if record else MISSING_ASSET_VALUE for record in records],
            dtype="string",
        )
    enriched[ASSET_FLAG_COLUMN] = pd.array(
        [LISTED_LABEL if record else NOT_LISTED_LABEL for record in records],
        dtype="string",
    )
    return enriched


def classify_status(status: str) -> str:
    """Agrupa o status da atividade nas categorias usadas pelos painéis."""
    normalized = status.casefold()
    if "conclu" in normalized:
        return "Concluída"
    if normalized == "pendente":
        return "Pendente"
    if normalized == "em rota":
        return "Em rota"
    return "Outros"


def parse_time_to_minutes(values: pd.Series) -> pd.Series:
    """Converte horários em minutos desde a meia-noite; horários inválidos viram NaN."""
    parts = values.str.extract(_TIME_PATTERN)
    hours = pd.to_numeric(parts[0], errors="coerce")
    minutes = pd.to_numeric(parts[1], errors="coerce")
    valid = hours.between(0, 23) & minutes.between(0, 59)
    return (hours * 60 + minutes).where(valid)


def normalize_time(values: pd.Series) -> pd.Series:
    """Horário no formato h:mm; o que não puder ser lido fica como veio do CSV."""
    minutes = parse_time_to_minutes(values)
    formatted = minutes.map(
        lambda value: f"{int(value) // 60:02d}:{int(value) % 60:02d}"
        if pd.notna(value)
        else pd.NA
    ).astype("string")
    return formatted.where(minutes.notna(), values)


def add_derived_columns(activities: pd.DataFrame) -> pd.DataFrame:
    """Acrescenta o grupo de status e a duração em minutos de cada atividade."""
    enriched = activities.copy()
    enriched["Grupo de status"] = enriched["Status da Atividade"].map(classify_status)

    duration = parse_time_to_minutes(enriched["Fim"]) - parse_time_to_minutes(
        enriched["Início"]
    )

    # OS que viram a noite têm o fim antes do início. A correção só vale quando a
    # duração resultante é plausível; senão, o horário é tratado como inválido.
    crosses_midnight = duration < 0
    corrected = duration + MINUTES_PER_DAY
    duration = duration.where(~crosses_midnight, corrected)
    invalid = crosses_midnight & (corrected > MAX_OVERNIGHT_MINUTES)
    enriched["Duração (min)"] = duration.where(~invalid)
    return enriched


def summarize_by(
    activities: pd.DataFrame, group_column: str, group_label: str
) -> pd.DataFrame:
    """Resume O.S. distintas por técnico ou cidade, das maiores para as menores."""
    if activities.empty:
        return pd.DataFrame(columns=[group_label, *SUMMARY_COLUMNS])

    work_orders = clean_text(activities["Número da WO"])
    group_values = clean_text(activities[group_column])
    valid_order = is_present(work_orders)
    has_group = is_present(group_values)

    rows = activities.loc[valid_order].copy()
    if rows.empty:
        return pd.DataFrame(columns=[group_label, *SUMMARY_COLUMNS])

    rows["_SummaryWO"] = work_orders.loc[rows.index]
    rows["_SummaryGroup"] = group_values.loc[rows.index]
    rows["_SummaryHasGroup"] = has_group.loc[rows.index]
    status_priority = {
        status: position for position, status in enumerate(STATUS_GROUPS)
    }
    rows["_SummaryStatusPriority"] = (
        rows["Grupo de status"].map(status_priority).fillna(len(STATUS_GROUPS))
    )
    rows = rows.sort_values(
        ["_SummaryHasGroup", "_SummaryStatusPriority"],
        ascending=[False, True],
        kind="stable",
    ).drop_duplicates("_SummaryWO", keep="first")
    rows = rows.loc[rows["_SummaryHasGroup"]].copy()
    if rows.empty:
        return pd.DataFrame(columns=[group_label, *SUMMARY_COLUMNS])

    counts = pd.crosstab(rows["_SummaryGroup"], rows["Grupo de status"])
    summary = pd.DataFrame(index=counts.index)
    for group in STATUS_GROUPS:
        summary[group] = (
            counts[group].astype(int) if group in counts.columns else 0
        )
    summary["Total"] = summary[list(STATUS_GROUPS)].sum(axis=1).astype(int)
    summary["Conclusão"] = (
        summary["Concluída"] / summary["Total"].where(summary["Total"].ne(0))
    ).fillna(0.0)

    durations = rows.groupby("_SummaryGroup")["Duração (min)"].agg(
        ["mean", "median", "sum", "count"]
    )
    summary["Tempo médio (min)"] = durations["mean"]
    summary["Tempo mediano (min)"] = durations["median"]
    summary["Horas em atendimento"] = durations["sum"] / 60
    summary["OS com horário"] = durations["count"].astype(int)

    summary = (
        summary.reset_index()
        .rename(columns={"_SummaryGroup": group_label})
        .sort_values(["Total", group_label], ascending=[False, True], kind="stable")
        .reset_index(drop=True)
    )
    return summary[[group_label, *SUMMARY_COLUMNS]]


def most_frequent_type(activities: pd.DataFrame, group_column: str) -> pd.Series:
    """Tipo de atividade mais frequente por técnico ou cidade."""
    groups = clean_text(activities[group_column])
    types = clean_text(activities["Tipo de Atividade.1"])
    valid = is_present(groups) & is_present(types)
    if not valid.any():
        return pd.Series(dtype="string", name="Tipo de Atividade.1")
    rows = pd.DataFrame({"_Group": groups[valid], "_Type": types[valid]})
    result = pd.crosstab(rows["_Group"], rows["_Type"]).idxmax(axis=1)
    result.index.name = group_column
    result.name = "Tipo de Atividade.1"
    return result


def distinct_values(
    activities: pd.DataFrame, group_column: str, value_column: str
) -> pd.Series:
    """Quantidade de valores distintos por técnico ou cidade."""
    groups = clean_text(activities[group_column])
    values = clean_text(activities[value_column])
    valid = is_present(groups) & is_present(values)
    if not valid.any():
        return pd.Series(dtype="int64", name=value_column)
    rows = pd.DataFrame({"_Group": groups[valid], "_Value": values[valid]})
    result = rows.groupby("_Group")["_Value"].nunique()
    result.index.name = group_column
    result.name = value_column
    return result


def status_groups(summary: pd.DataFrame) -> list[str]:
    """Grupos de status que aparecem no resumo, na ordem de exibição."""
    return [group for group in STATUS_GROUPS if summary[group].sum() > 0]


def summary_table(
    summary: pd.DataFrame,
    group_label: str,
    extra_columns: list[str],
    front_columns: list[str] | None = None,
) -> pd.DataFrame:
    """Tabela do resumo exibida na tela, com os números já arredondados.

    A conclusão fica arredondada em duas casas para a barra de progresso e as
    durações vão como texto em horas e minutos, que ordenam corretamente.
    As colunas de `front_columns` entram logo depois do nome do grupo.
    """
    table = pd.DataFrame(index=summary.index)
    table[group_label] = summary[group_label]
    for column in front_columns or []:
        table[column] = summary[column]
    table["OS"] = summary["Total"]
    for group in status_groups(summary):
        table[group] = summary[group]
    table["Conclusão"] = summary["Conclusão"].round(2)
    table["Tempo médio"] = summary["Tempo médio (min)"].map(format_hours_minutes)
    table["Horas"] = (summary["Horas em atendimento"] * 60).map(format_hours_minutes)
    for column in extra_columns:
        table[column] = summary[column]
    return table


def summary_csv(
    summary: pd.DataFrame,
    group_label: str,
    extra_columns: list[str],
    front_columns: list[str] | None = None,
) -> bytes:
    """CSV do resumo com os números no padrão brasileiro."""
    exported = summary[
        [
            group_label,
            "Total",
            *status_groups(summary),
            "Conclusão",
            "Tempo médio (min)",
            "Tempo mediano (min)",
            "Horas em atendimento",
            *extra_columns,
        ]
    ].copy()
    exported["Conclusão"] = exported["Conclusão"].map(format_percent)
    exported["Horas em atendimento"] = exported["Horas em atendimento"].fillna(0)
    for column in ("Tempo médio (min)", "Tempo mediano (min)", "Horas em atendimento"):
        exported[column] = exported[column].map(format_decimal)
    exported = exported.rename(
        columns={
            "Total": "OS",
            "Conclusão": "Conclusão (%)",
            "Horas em atendimento": "Horas",
        }
    )
    for position, column in enumerate(front_columns or [], start=1):
        exported.insert(position, column, summary[column].to_numpy())
    return exported.to_csv(index=False).encode("utf-8-sig")


def completion_color(rate: float) -> list[int]:
    """Cor RGB da taxa de conclusão, do vermelho (0%) ao verde (100%)."""
    rate = min(max(float(rate), 0.0), 1.0)
    stops = (
        (0.0, _rgb(COMPLETION_COLORS[0])),
        (0.5, _rgb(COMPLETION_COLORS[1])),
        (1.0, _rgb(COMPLETION_COLORS[2])),
    )
    for (start_rate, start), (end_rate, end) in zip(stops, stops[1:]):
        if rate <= end_rate:
            position = (rate - start_rate) / (end_rate - start_rate)
            return [round(a + (b - a) * position) for a, b in zip(start, end)]
    return list(stops[-1][1])


def _rgb(color: str) -> tuple[int, int, int]:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


def format_integer(value: int) -> str:
    """Formata um número inteiro no padrão brasileiro (1.234)."""
    return f"{int(value):,}".replace(",", ".")


def format_decimal(value: float, decimals: int = 1, empty: str = "") -> str:
    """Formata um número decimal no padrão brasileiro (1.234,5)."""
    if pd.isna(value):
        return empty
    integer_part, _, decimal_part = f"{value:,.{decimals}f}".partition(".")
    integer_part = integer_part.replace(",", ".")
    return f"{integer_part},{decimal_part}" if decimal_part else integer_part


def format_percent(value: float) -> str:
    """Formata uma proporção como porcentagem (85,7%)."""
    return f"{format_decimal(value * 100)}%"


def format_duration(minutes: float) -> str:
    """Formata uma duração em minutos como texto (1h 25min)."""
    if pd.isna(minutes):
        return "—"
    hours, remaining = divmod(int(round(minutes)), 60)
    if hours == 0:
        return f"{remaining} min"
    return f"{hours}h {remaining:02d}min"


def format_hours_minutes(minutes: float) -> str:
    """Formata uma duração como horas e minutos (01:25).

    O zero à esquerda mantém a ordem correta quando a coluna é ordenada como texto.
    """
    if pd.isna(minutes):
        return "—"
    hours, remaining = divmod(int(round(minutes)), 60)
    return f"{hours:02d}:{remaining:02d}"


HEATMAP_PERIODS = (
    ("Manhã · 08–12", 8 * 60, 12 * 60),
    ("Tarde I · 12–15", 12 * 60, 15 * 60),
    ("Tarde II · 15–18", 15 * 60, 18 * 60),
)


def break_rate(frame: pd.DataFrame, contract_column: str | None) -> tuple[float, int, int]:
    executed_orders = count_orders(frame, frame["_Executada"])
    unproductive_orders = count_orders(frame, frame["_Improdutiva"])
    denominator = executed_orders + unproductive_orders

    if contract_column:
        executed = entity_set(frame.loc[frame["_Executada"]], contract_column)
        unproductive = entity_set(frame.loc[frame["_Improdutiva"]], contract_column)
        unproductive -= executed
        executed_count = len(executed)
        unproductive_count = len(unproductive)
    else:
        executed_count = executed_orders
        unproductive_count = unproductive_orders

    return (
        unproductive_orders / denominator if denominator else 0.0,
        executed_count,
        unproductive_count,
    )


def prepare_dashboard_orders(
    activities: pd.DataFrame, *, by_date: bool = False
) -> pd.DataFrame:
    """Classifica O.S.; `by_date` conta a mesma O.S. em dias de rota distintos."""
    data = activities.copy()
    work_orders = clean_text(data["Número da WO"])
    valid_wo = is_present(work_orders)
    data = data.loc[valid_wo].copy()
    if data.empty:
        data["_DashboardWO"] = pd.Series(dtype="string")
        data["_ResultadoOSError"] = pd.Series(dtype="string")
        data["_PrioridadeResultado"] = pd.Series(dtype="int64")
        data["_MotivoQuebra"] = pd.Series(dtype="string")
        return data

    data["_DashboardWO"] = work_orders.loc[data.index]

    baixa_status = (
        clean_text(data["_StatusBaixa"]).map(normalize_header)
        if "_StatusBaixa" in data.columns
        else pd.Series("", index=data.index, dtype="string")
    )
    status = (
        clean_text(data["Status da Atividade"]).map(normalize_header)
        if "Status da Atividade" in data.columns
        else pd.Series("", index=data.index, dtype="string")
    )
    os_type_column = find_column(list(data.columns), "Tipo de OS")
    os_type = (
        clean_text(data[os_type_column]).map(normalize_header)
        if os_type_column
        else pd.Series("", index=data.index, dtype="string")
    )
    unproductive = (
        baixa_status.eq("nao executada")
        | os_type.str.contains("improdutiv", regex=False)
        | status.str.contains("improdutiv", regex=False)
    )
    executed = (
        baixa_status.eq("executada")
        | os_type.str.contains("produtiv", regex=False)
        | status.str.contains("conclu|execut", regex=True)
    ) & ~unproductive
    data["_ResultadoOSError"] = "Pendente"
    data.loc[unproductive, "_ResultadoOSError"] = "Improdutiva"
    data.loc[executed, "_ResultadoOSError"] = "Executada"

    # Uma O.S. é uma unidade. Quando há linhas repetidas, a concluída prevalece;
    # caso contrário, conserva-se a primeira linha que permite detalhar a quebra.
    data["_PrioridadeResultado"] = (
        data["_ResultadoOSError"]
        .map({"Pendente": 0, "Improdutiva": 1, "Executada": 2})
        .fillna(0)
        .astype(int)
    )
    data = data.sort_values("_PrioridadeResultado", ascending=False, kind="stable")
    identity_columns = ["_DashboardWO"]
    if by_date and "Data" in data.columns:
        identity_columns.insert(0, "Data")
    data = data.drop_duplicates(identity_columns, keep="first").copy()

    reason_column = find_column(list(data.columns), "baixa")
    if "_Baixa" in data.columns:
        reason = clean_text(data["_Baixa"])
    elif reason_column:
        reason = clean_text(data[reason_column])
    else:
        reason = pd.Series("", index=data.index, dtype="string")
    data["_MotivoQuebra"] = reason.where(
        is_present(reason),
        "Sem código / motivo informado",
    )
    return data


def break_summary(orders: pd.DataFrame, dimension: str) -> pd.DataFrame:
    """Volume e taxa de quebra por motivo, técnico ou cidade."""
    columns = [
        dimension,
        "O.S. improdutivas",
        "O.S. executadas",
        "O.S. avaliadas",
        "Taxa de quebra",
    ]
    if orders.empty or "_ResultadoOSError" not in orders.columns:
        return pd.DataFrame(columns=columns)
    eligible = orders.loc[
        orders["_ResultadoOSError"].isin(["Executada", "Improdutiva"])
    ].copy()
    if eligible.empty:
        return pd.DataFrame(columns=columns)

    labels = (
        clean_text(eligible[dimension])
        if dimension in eligible.columns
        else pd.Series("Não informado", index=eligible.index, dtype="string")
    )
    eligible[dimension] = labels.where(is_present(labels), "Não informado")
    counts = (
        eligible.groupby([dimension, "_ResultadoOSError"], sort=False)["_DashboardWO"]
        .nunique()
        .unstack(fill_value=0)
    )
    summary = pd.DataFrame(index=counts.index)
    improdutivas = counts["Improdutiva"] if "Improdutiva" in counts.columns else 0
    executadas = counts["Executada"] if "Executada" in counts.columns else 0
    summary["O.S. improdutivas"] = improdutivas
    summary["O.S. executadas"] = executadas
    summary["O.S. avaliadas"] = (
        summary["O.S. improdutivas"] + summary["O.S. executadas"]
    )
    for column in ("O.S. improdutivas", "O.S. executadas", "O.S. avaliadas"):
        summary[column] = pd.to_numeric(summary[column], errors="coerce").fillna(0).astype(int)
    summary["Taxa de quebra"] = summary["O.S. improdutivas"].div(
        summary["O.S. avaliadas"].where(summary["O.S. avaliadas"].ne(0))
    ).fillna(0.0)
    return (
        summary.reset_index()
        .sort_values(
            ["O.S. improdutivas", "Taxa de quebra", dimension],
            ascending=[False, False, True],
            kind="stable",
        )
        .reset_index(drop=True)[columns]
    )


def demand_heatmap(activities: pd.DataFrame) -> tuple[pd.DataFrame, int, int]:
    """Matriz O.S. únicas por data e faixa de início; retorna ausências de horário."""
    data = activities.copy()
    minutes = parse_time_to_minutes(data["Início"])
    data["_MinutosInicio"] = minutes
    period_labels = [period[0] for period in HEATMAP_PERIODS]
    data["_FaixaHoraria"] = pd.NA
    for label, start, end in HEATMAP_PERIODS:
        data.loc[minutes.ge(start) & minutes.lt(end), "_FaixaHoraria"] = label

    dates = clean_text(data["Data"])
    valid_date = is_present(dates)
    valid_time = data["_FaixaHoraria"].notna()
    work_orders = clean_text(data["Número da WO"])
    valid_wo = is_present(work_orders)

    usable = data.loc[valid_date & valid_time & valid_wo].copy()
    usable["Data"] = dates.loc[usable.index]
    usable["Número da WO"] = work_orders.loc[usable.index]
    usable = usable.sort_values("_MinutosInicio", kind="stable").drop_duplicates(
        ["Data", "Número da WO"]
    )
    if usable.empty:
        matrix = pd.DataFrame(columns=period_labels)
        return matrix, int((~valid_time).sum()), int((valid_time & ~valid_date).sum())

    ordered_dates = sorted(
        usable["Data"].unique(),
        key=lambda value: pd.to_datetime(value, dayfirst=True, errors="coerce"),
    )
    matrix = (
        usable.groupby(["Data", "_FaixaHoraria"])["Número da WO"]
        .nunique()
        .unstack(fill_value=0)
        .reindex(index=ordered_dates, columns=period_labels, fill_value=0)
    )
    missing_time = int((~valid_time).sum())
    missing_date = int((valid_time & ~valid_date).sum())
    return matrix, missing_time, missing_date


def workload_summary(activities: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Carga diária por técnico; limites relativos sinalizam picos e baixa carga."""
    orders = prepare_dashboard_orders(activities, by_date=True)
    eligible = orders.copy()
    for column in ("Recurso", "Data"):
        if column in eligible.columns:
            eligible[column] = clean_text(eligible[column])
        else:
            eligible[column] = pd.Series("", index=eligible.index, dtype="string")
    eligible = eligible.loc[
        is_present(eligible["Recurso"]) & is_present(eligible["Data"])
    ].copy()
    if eligible.empty:
        return pd.DataFrame(), pd.DataFrame()

    daily = (
        eligible.groupby(["Data", "Recurso"], as_index=False)
        .agg(
            **{
                "O.S. atribuídas": ("_DashboardWO", "nunique"),
                "O.S. executadas": (
                    "_ResultadoOSError",
                    lambda values: int(values.eq("Executada").sum()),
                ),
            }
        )
    )
    daily_average = daily.groupby("Data")["O.S. atribuídas"].transform("mean")
    daily["Índice de carga"] = daily["O.S. atribuídas"].div(daily_average.where(daily_average.ne(0)))
    daily["Faixa de carga"] = "Equilibrada"
    daily.loc[daily["Índice de carga"].lt(0.7), "Faixa de carga"] = "Baixa (<70% da média)"
    daily.loc[daily["Índice de carga"].gt(1.3), "Faixa de carga"] = "Alta (>130% da média)"

    summary = (
        daily.groupby("Recurso")
        .agg(
            **{
                "O.S. totais": ("O.S. atribuídas", "sum"),
                "O.S./dia ativo": ("O.S. atribuídas", "mean"),
                "Executadas/dia": ("O.S. executadas", "mean"),
                "Índice de carga": ("Índice de carga", "mean"),
                "Dias analisados": ("Data", "nunique"),
                "Dias de carga alta": ("Faixa de carga", lambda values: int(values.str.startswith("Alta").sum())),
                "Dias de carga baixa": ("Faixa de carga", lambda values: int(values.str.startswith("Baixa").sum())),
            }
        )
        .reset_index()
    )
    summary["Carga relativa"] = "Equilibrada"
    summary.loc[summary["Índice de carga"].lt(0.7), "Carga relativa"] = "Baixa"
    summary.loc[summary["Índice de carga"].gt(1.3), "Carga relativa"] = "Alta"
    return summary.sort_values("O.S./dia ativo", ascending=False).reset_index(drop=True), daily


def management_group_table(
    orders: pd.DataFrame,
    dimensions: list[tuple[str, str]],
    *,
    count_technicians: bool = False,
    count_cities: bool = False,
) -> pd.DataFrame:
    """Gera O.S. e taxas por data e pelas dimensões escolhidas."""
    display_columns = [label for label, _ in dimensions]
    metric_columns = [
        "O.S. total",
        "O.S. executadas",
        "O.S. improdutivas",
        "O.S. pendentes",
        "Taxa de conclusão",
        "Taxa de quebra",
    ]
    if count_technicians:
        metric_columns.append("Técnicos")
    if count_cities:
        metric_columns.append("Cidades")
    if orders.empty:
        return pd.DataFrame(columns=[*display_columns, *metric_columns])

    group_columns = [column for _, column in dimensions]
    grouped_orders = orders.copy()
    for label, column in dimensions:
        if column not in grouped_orders.columns:
            grouped_orders[column] = "Não informado"
        values = clean_text(grouped_orders[column])
        missing_label = "Sem data" if label == "Data" else "Não informado"
        grouped_orders[column] = values.where(is_present(values), missing_label)

    rows: list[dict[str, Any]] = []
    grouping: str | list[str] = (
        group_columns[0] if len(group_columns) == 1 else group_columns
    )
    for group_key, group in grouped_orders.groupby(grouping, dropna=False, sort=False):
        keys = group_key if isinstance(group_key, tuple) else (group_key,)
        record: dict[str, Any] = {
            label: str(value).strip() for (label, _), value in zip(dimensions, keys)
        }
        total = count_orders(group)
        executed = count_orders(group, group["_ResultadoOSError"].eq("Executada"))
        unproductive = count_orders(group, group["_ResultadoOSError"].eq("Improdutiva"))
        pending = count_orders(group, group["_ResultadoOSError"].eq("Pendente"))
        evaluated = executed + unproductive
        record.update(
            {
                "O.S. total": total,
                "O.S. executadas": executed,
                "O.S. improdutivas": unproductive,
                "O.S. pendentes": pending,
                "Taxa de conclusão": executed / total if total else 0.0,
                "Taxa de quebra": unproductive / evaluated if evaluated else 0.0,
            }
        )
        if count_technicians:
            technician_ids = clean_text(group["_EquipeIdentificador"])
            record["Técnicos"] = int(
                technician_ids[is_present(technician_ids)].nunique()
            )
        if count_cities:
            city_values = clean_text(group["Cidade"])
            record["Cidades"] = int(city_values[is_present(city_values)].nunique())
        rows.append(record)

    summary = pd.DataFrame(rows, columns=[*display_columns, *metric_columns])
    if "Data" in summary.columns:
        summary["_DataOrdenacao"] = pd.to_datetime(
            summary["Data"], dayfirst=True, errors="coerce"
        )
        sort_columns = [
            "_DataOrdenacao",
            *[column for column in display_columns if column != "Data"],
        ]
        summary = summary.sort_values(
            sort_columns, kind="stable", na_position="last"
        ).drop(columns="_DataOrdenacao")
    return summary.reset_index(drop=True)


def management_report_tables(
    activities: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Resumo diário, por equipe e por cidade para o período carregado."""
    orders = prepare_dashboard_orders(activities, by_date=True)
    if orders.empty:
        empty = pd.DataFrame()
        return empty, empty, empty

    fallback_values = {
        "_EquipeMonitor": "Sem cadastro",
        "_EquipeBase": "Sem cadastro",
        "_EquipeSituacao": "Sem cadastro",
        "_EquipeLogin": "Não informado",
        "_EquipeTecnico": "Sem cadastro",
        "_EquipeIdentificador": "Não informado",
    }
    for column, value in fallback_values.items():
        if column not in orders.columns:
            orders[column] = value
        else:
            cleaned = clean_text(orders[column])
            orders[column] = cleaned.where(is_present(cleaned), value)
    date_values = (
        clean_text(orders["Data"])
        if "Data" in orders.columns
        else pd.Series("Sem data", index=orders.index, dtype="string")
    )
    orders["Data"] = date_values.where(is_present(date_values), "Sem data")

    daily = management_group_table(
        orders,
        [("Data", "Data")],
        count_technicians=True,
        count_cities=True,
    )
    team = management_group_table(
        orders,
        [
            ("Data", "Data"),
            ("Monitor", "_EquipeMonitor"),
            ("Base", "_EquipeBase"),
            ("Situação do técnico", "_EquipeSituacao"),
            ("Login do técnico", "_EquipeLogin"),
            ("Técnico", "_EquipeTecnico"),
        ],
    )
    cities = management_group_table(
        orders,
        [("Data", "Data"), ("Cidade", "Cidade")],
        count_technicians=True,
    )
    return daily, team, cities


def management_workbook(
    daily: pd.DataFrame,
    team: pd.DataFrame,
    cities: pd.DataFrame,
    source_name: str,
    selected_filters: dict[str, list[str]],
) -> bytes:
    """Monta um XLSX formatado com abas diária, equipe, cidade e filtros."""

    filter_names = {
        **{column: label for label, column in TEAM_FILTERS.items()},
        "Status da Atividade": "Status da O.S.",
        "Tipo de Atividade.1": "Tipo de atividade",
        "Cidade": "Cidade",
        "_Baixa": "Código de baixa",
        "_StatusBaixa": "Situação da baixa",
        "_Busca": "Busca livre",
    }
    applied_filters = [
        {"Filtro": filter_names.get(column, column), "Seleção": ", ".join(values)}
        for column, values in selected_filters.items()
        if values
    ]
    if not applied_filters:
        applied_filters = [{"Filtro": "Filtros", "Seleção": "Todos os registros"}]
    dates = daily["Data"].astype(str).tolist() if "Data" in daily else []
    period = f"{dates[0]} a {dates[-1]}" if dates else "Sem data"
    metadata = pd.DataFrame(
        [
            {"Item": "Relatório", "Valor": "Acompanhamento da rota diária"},
            {"Item": "Arquivo", "Valor": source_name},
            {"Item": "Período", "Valor": period},
            {"Item": "Gerado em", "Valor": datetime.now().strftime("%d/%m/%Y %H:%M")},
            *[{"Item": row["Filtro"], "Valor": row["Seleção"]} for row in applied_filters],
        ]
    )

    output = BytesIO()
    sheets = {
        "Por período": daily,
        "Por equipe": team,
        "Por cidade": cities,
        "Filtros": metadata,
    }
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        for sheet_name, frame in sheets.items():
            frame.to_excel(writer, sheet_name=sheet_name, index=False)
        workbook = writer.book
        header_fill = PatternFill("solid", fgColor="012869")
        header_font = Font(color="FFFFFF", bold=True)
        accent = Side(style="medium", color="F37C04")
        for worksheet in workbook.worksheets:
            worksheet.freeze_panes = "A2"
            worksheet.sheet_view.showGridLines = False
            worksheet.auto_filter.ref = worksheet.dimensions
            for cell in worksheet[1]:
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(vertical="center", wrap_text=True)
                cell.border = Border(bottom=accent)
            worksheet.row_dimensions[1].height = 30
            for column_index, cells in enumerate(worksheet.columns, start=1):
                values = [len(str(cell.value or "")) for cell in cells]
                width = min(38, max(12, max(values, default=10) + 2))
                worksheet.column_dimensions[get_column_letter(column_index)].width = width
                header = str(worksheet.cell(1, column_index).value or "")
                for cell in list(cells)[1:]:
                    if "Taxa de" in header:
                        cell.number_format = "0.0%"
                    elif header.startswith("O.S.") or header in {"Técnicos", "Cidades"}:
                        cell.number_format = "#,##0"
    return output.getvalue()


TEAM_FILTERS = {
    "Monitor": "_EquipeMonitor",
    "Base": "_EquipeBase",
    "Situação do técnico": "_EquipeSituacao",
    "Login do técnico": "_EquipeLogin",
}


def normalize_header(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value.casefold())
    return "".join(char for char in normalized if not unicodedata.combining(char))


def find_column(columns: list[str], keyword: str) -> str | None:
    normalized_keyword = normalize_header(keyword)
    return next(
        (column for column in columns if normalized_keyword in normalize_header(column)),
        None,
    )


def baixa_label(value: str, mapping: dict[str, tuple[str, str]]) -> str:
    value = str(value).strip()
    if not value or value.casefold() in EMPTY_VALUES:
        return "Não informado"
    match = re.search(r"\b(\d{3})\b", value)
    if match and match.group(1) in mapping:
        description = mapping[match.group(1)][0]
        return f"{match.group(1)} - {description}"
    return value


def baixa_status(value: str, mapping: dict[str, tuple[str, str]]) -> str:
    value = str(value).strip()
    if not value or value.casefold() in EMPTY_VALUES:
        return "Não mapeado"
    match = re.search(r"\b(\d{3})\b", value)
    key = match.group(1) if match else normalize_header(value)
    if key in mapping:
        return mapping[key][1]
    # Bases com status literal da baixa (ex.: aba Base do Rota ABCDM, que
    # traz "Executada"/"Não Executada" em vez de código de 3 dígitos).
    if key == "executada":
        return "Executada"
    if key == "nao executada":
        return "Não Executada"
    return "Não mapeado"


def count_orders(
    frame: pd.DataFrame,
    mask: pd.Series | None = None,
    identity_column: str | None = None,
) -> int:
    """Conta O.S. (ou outra identidade) distintas, ignorando valores vazios."""
    selected = frame if mask is None else frame.loc[mask]
    if selected.empty:
        return 0
    if identity_column:
        return len(entity_set(selected, identity_column))

    order_ids = clean_text(selected["Número da WO"])
    return int(order_ids[is_present(order_ids)].nunique())


def entity_set(frame: pd.DataFrame, column: str) -> set[str]:
    """Valores distintos preenchidos de uma coluna (sem sentinelas vazias)."""
    values = clean_text(frame[column])
    return set(values[is_present(values)].tolist())


def count_orders_without_value(frame: pd.DataFrame, column: str) -> int:
    """Conta O.S. sem valor válido em uma dimensão, sem repetir números da WO."""
    work_orders = clean_text(frame["Número da WO"])
    valid_order = is_present(work_orders)
    if not valid_order.any():
        return 0
    values = clean_text(frame[column])
    has_value = is_present(values)
    assignments = pd.DataFrame(
        {"WO": work_orders[valid_order], "HasValue": has_value[valid_order]}
    )
    return int((~assignments.groupby("WO", sort=False)["HasValue"].any()).sum())

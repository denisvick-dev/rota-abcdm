"""Tratamento dos dados das atividades exibidas nos painéis da rota ABCDM."""

from __future__ import annotations

import re
from typing import NamedTuple, cast
import unicodedata

import pandas as pd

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

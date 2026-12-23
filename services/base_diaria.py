"""Carregamento e preparação da base diária de atividades (services)."""

from __future__ import annotations

import csv
import re
from datetime import date
from io import BytesIO, StringIO
from pathlib import Path
from typing import Any, NamedTuple

import pandas as pd

from services.atividades import (
    ASSET_JOIN_COLUMNS,
    EMPTY_VALUES,
    add_derived_columns,
    build_asset_index,
    clean_text,
    is_present,
    normalize_person,
)
from services.atividades import (
    baixa_label as baixa_label,
)
from services.atividades import (
    baixa_status as baixa_status,
)
from services.atividades import (
    count_orders as count_orders,
)
from services.atividades import (
    count_orders_without_value as count_orders_without_value,
)
from services.atividades import (
    entity_set as entity_set,
)
from services.atividades import (
    find_column as find_column,
)
from services.atividades import (
    normalize_header as normalize_header,
)

REQUIRED_COLUMNS = [
    "Recurso",
    "Data",
    "Status da Atividade",
    "Endereço",
    "Cidade",
    "Início",
    "Fim",
    "Tipo de Atividade.1",
    "Número da WO",
]


DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "base"


BAIXAS_FILE = DATA_DIR / "baixas.tsv"


ASSETS_FILE = DATA_DIR / "ativos.csv"


ASSETS_SHEET_URL = (
    "https://docs.google.com/spreadsheets/d/"
    "1LQKDcLshC6XSXLBVWaEYSpxrro6uydyU9pwDLc38pEg/edit?gid=1927424162#gid=1927424162"
)


ASSET_COLUMNS = [
    "RE",
    "Login",
    "Técnico",
    "Monitor",
    "U.N.",
    "Base",
    "Situação",
    "Ultima_Modificacao",
]






def load_baixas() -> dict[str, tuple[str, str]]:
    reference = pd.read_csv(BAIXAS_FILE, sep="\t", dtype=str, keep_default_na=False)
    mapping: dict[str, tuple[str, str]] = {}
    for value, status in zip(reference["Cód.Baixa"], reference["Status"]):
        match = re.match(r"^\s*(\d+)\s*-\s*(.+?)\s*$", value)
        if match:
            # Mantém a primeira descrição da referência para códigos repetidos.
            mapping.setdefault(match.group(1), (match.group(2), status.strip()))
        else:
            mapping.setdefault(normalize_header(value.strip()), (value.strip(), status.strip()))
    return mapping






def _parece_csv_textual(contents: bytes) -> bool:
    """True se o conteúdo parece texto CSV (usado quando falta a extensão)."""
    if not contents:
        return False
    texto = ""
    if contents[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            texto = contents.decode("utf-16")
        except (UnicodeDecodeError, UnicodeError):
            return False
    else:
        if b"\x00" in contents[:4096]:
            return False
        try:
            texto = contents.decode("utf-8-sig")
        except (UnicodeDecodeError, UnicodeError):
            return False
    amostra = texto[:8192]
    return any(separador in amostra for separador in (";", ",", "\t", "|"))


def _cidade_por_cep(cep: str) -> str:
    """Cidade do ABCDM pela faixa do CEP (aproximação metropolitana)."""
    digitos = re.sub(r"\D", "", str(cep))
    if len(digitos) < 5:
        return ""
    numero = int(digitos[:5])
    if 9000 <= numero <= 9299:
        return "Santo André"
    if 9300 <= numero <= 9399:
        return "Mauá"
    if 9400 <= numero <= 9449:
        return "Ribeirão Pires"
    if 9500 <= numero <= 9599:
        return "São Caetano do Sul"
    if 9600 <= numero <= 9899:
        return "São Bernardo do Campo"
    if 9900 <= numero <= 9989:
        return "Diadema"
    return ""


def _inicio_por_periodo(periodo: str) -> str:
    """Horário inicial de referência pela janela do dia (só p/ heatmap)."""
    valor = str(periodo).casefold()
    if "manh" in valor:
        return "08:00"
    if "tarde ii" in valor or "tarde 2" in valor:
        return "17:00"
    if "tarde" in valor:
        return "13:00"
    return ""


def load_activities(
    contents: bytes,
    file_name: str,
    sheet_name: str | int | None = None,
) -> pd.DataFrame:
    file_extension = Path(file_name).suffix.casefold()
    # Downloads (ex.: Google Drive) podem vir sem extensão ou com extensão
    # divergente: o conteúdo manda — assinatura ZIP (PK) é XLSX/XLSM e
    # texto com delimitador é CSV.
    eh_zip = contents[:2] == b"PK"
    if eh_zip or file_extension in {".xlsx", ".xlsm"}:
        data = pd.read_excel(
            BytesIO(contents),
            dtype=str,
            keep_default_na=False,
            engine="openpyxl",
            **({"sheet_name": sheet_name} if sheet_name is not None else {}),
        )
    elif file_extension == ".csv" or _parece_csv_textual(contents):
        encodings = ("utf-8-sig", "utf-16", "cp1252", "latin1")
        text = ""
        for encoding in encodings:
            try:
                text = contents.decode(encoding)
                break
            except (UnicodeDecodeError, UnicodeError):
                continue

        if not text.strip():
            raise pd.errors.EmptyDataError("O arquivo CSV está vazio.")

        delimitadores: list[str] = []
        try:
            delimitador = csv.Sniffer().sniff(
                text[:8192],
                delimiters=";,|\t",
            ).delimiter
            delimitadores.append(delimitador)
        except csv.Error:
            pass
        delimitadores.extend(
            separator
            for separator in (";", ",", "\t", "|")
            if separator not in delimitadores
        )

        melhor: pd.DataFrame | None = None
        melhor_quantidade_colunas = -1
        erros: list[Exception] = []
        for separator in delimitadores:
            try:
                candidato = pd.read_csv(
                    StringIO(text),
                    dtype=str,
                    keep_default_na=False,
                    sep=separator,
                    engine="python",
                )
            except Exception as error:
                erros.append(error)
                continue
            quantidade = len(candidato.columns)
            if quantidade > melhor_quantidade_colunas:
                melhor = candidato
                melhor_quantidade_colunas = quantidade

        if melhor is None or (melhor_quantidade_colunas == 1 and erros):
            for separator in delimitadores:
                try:
                    candidato = pd.read_csv(
                        StringIO(text),
                        dtype=str,
                        keep_default_na=False,
                        sep=separator,
                        engine="python",
                        quoting=csv.QUOTE_NONE,
                    )
                except Exception as error:
                    erros.append(error)
                    continue
                quantidade = len(candidato.columns)
                if quantidade > melhor_quantidade_colunas:
                    melhor = candidato
                    melhor_quantidade_colunas = quantidade

        if melhor is None:
            detalhe = str(erros[-1]) if erros else "sem padrão reconhecível"
            raise pd.errors.ParserError(
                f"Não foi possível identificar o separador CSV ({detalhe})."
            )
        data = melhor
    else:
        formato = file_extension or "sem extensão"
        raise ValueError(
            f"Formato de arquivo não suportado: {formato}. "
            "Use CSV, XLSX ou XLSM."
        )

    data.columns = [str(column).strip() for column in data.columns]
    if "Tipo de Atividade.1" not in data.columns:
        for origem_tipo in ("Tipo de Atividade", "Tipo Atividade"):
            if origem_tipo in data.columns:
                data = data.rename(
                    columns={origem_tipo: "Tipo de Atividade.1"}
                )
                break

    # Schema alternativo da aba Base (Rota ABCDM): Status/Status.2 (duas
    # colunas de status), Monitor, Endereço Completo e Contrato*. Mapeia
    # para os nomes canônicos do painel apenas quando o canônico falta.
    if "Status da Atividade" not in data.columns:
        secundario = next(
            (c for c in ("Status.2", "Status.1") if c in data.columns), None
        )
        if secundario and "Status" in data.columns:
            data = data.rename(
                columns={
                    "Status": "Status da Baixa",
                    secundario: "Status da Atividade",
                }
            )
        elif secundario:
            data = data.rename(columns={secundario: "Status da Atividade"})
        elif "Status" in data.columns:
            data = data.rename(columns={"Status": "Status da Atividade"})
    if "Endereço" not in data.columns and "Endereço Completo" in data.columns:
        data = data.rename(columns={"Endereço Completo": "Endereço"})
    if "Número da WO" not in data.columns:
        # Concat.Os (O.S. concatenadas da aba Base) é a identidade da ordem;
        # Contrato* é o fallback.
        for origem_wo in ("Concat.Os", "Contrato*"):
            if origem_wo in data.columns:
                data["Número da WO"] = data[origem_wo]
                break

    # Derivações do schema da aba Base (arquivo do dia, sem Data/Cidade/
    # horários canônicos): preenche só quando a coluna canônica falta.
    if "Data" not in data.columns and "Período" in data.columns:
        # Arquivo operacional do dia: sem data na planilha, vale o dia corrente.
        data["Data"] = date.today().strftime("%d/%m/%Y")
    if "Início" not in data.columns and "Período" in data.columns:
        data["Início"] = data["Período"].map(_inicio_por_periodo)
    if "Fim" not in data.columns and "Fim Janela" in data.columns:
        data["Fim"] = data["Fim Janela"]
    if "Cidade" not in data.columns:
        coluna_cep = next(
            (c for c in ("CEP", "CEP/Código Postal") if c in data.columns), None
        )
        if coluna_cep:
            data["Cidade"] = data[coluna_cep].map(_cidade_por_cep)
    return data


def load_assets(contents: bytes) -> pd.DataFrame:
    data = pd.read_csv(
        BytesIO(contents),
        encoding="utf-8-sig",
        dtype=str,
        keep_default_na=False,
    )
    data.columns = [str(column).strip() for column in data.columns]
    return data


def load_asset_snapshot() -> pd.DataFrame | None:
    """Lista de ativos incluída no painel, ou None quando ela não pode ser usada."""
    try:
        assets = load_assets(ASSETS_FILE.read_bytes())
    except (
        OSError,
        UnicodeDecodeError,
        pd.errors.ParserError,
        pd.errors.EmptyDataError,
    ):
        return None
    if any(column not in assets for column in ("Técnico", *ASSET_JOIN_COLUMNS)):
        return None
    return assets


class PreparedActivities(NamedTuple):
    """Base limpa e as colunas opcionais que o CSV tiver."""

    data: pd.DataFrame
    contract_column: str | None
    baixa_column: str | None
    removed_empty_contracts: int


def prepare_activities(activities: pd.DataFrame) -> PreparedActivities:
    """Limpa a base, descarta contratos vazios e OS suspensas e calcula os derivados."""
    cleaned = activities.copy()
    for column in REQUIRED_COLUMNS:
        if column in cleaned.columns:
            cleaned[column] = clean_text(cleaned[column])
        else:
            cleaned[column] = pd.Series("", index=cleaned.index, dtype="string")

    # Contratos sem identificação não representam uma ordem válida para este painel.
    contract_column = None
    if "Contrato*" in cleaned.columns:
        valores = clean_text(cleaned["Contrato*"])
        if is_present(valores).any():
            contract_column = "Contrato*"
        elif "Número da WO" in cleaned.columns:
            valores_wo = clean_text(cleaned["Número da WO"])
            if is_present(valores_wo).any():
                contract_column = "Número da WO"
    elif "Contrato" in cleaned.columns:
        contract_column = "Contrato"
    elif "Número da WO" in cleaned.columns:
        contract_column = "Número da WO"
    if contract_column is None:
        contract_column = find_column(list(cleaned.columns), "contrato")
    removed_empty_contracts = 0
    if contract_column:
        contract_values = clean_text(cleaned[contract_column])
        cleaned[contract_column] = contract_values
        has_contract = is_present(contract_values)
        removed_empty_contracts = int((~has_contract).sum())
        cleaned = cleaned.loc[has_contract].copy()
    else:
        cleaned = cleaned.copy()

    cleaned = cleaned.loc[
        ~clean_text(cleaned["Status da Atividade"]).str.casefold().str.contains(
            "suspens", regex=False
        )
    ].copy()

    # Cód.Baixa (código de 3 dígitos) tem prioridade; sem ele, o
    # "Cód de Baixa 1" da planilha completa; depois qualquer coluna de baixa.
    baixa_column = (
        find_column(list(cleaned.columns), "cod.baixa")
        or ("Cód de Baixa 1" if "Cód de Baixa 1" in cleaned.columns else None)
        or find_column(list(cleaned.columns), "cod de baixa")
        or find_column(list(cleaned.columns), "baixa")
    )
    if baixa_column:
        baixa_descriptions = load_baixas()
        baixa_source = clean_text(cleaned[baixa_column])
        cleaned["_Baixa"] = baixa_source.map(
            lambda value: baixa_label(str(value), baixa_descriptions)
        )
        cleaned["_StatusBaixa"] = baixa_source.map(
            lambda value: baixa_status(str(value), baixa_descriptions)
        )

    return PreparedActivities(
        add_derived_columns(cleaned),
        contract_column,
        baixa_column,
        removed_empty_contracts,
    )


def filter_activities(
    activities: pd.DataFrame,
    selections: dict[str, list[str]],
    search: str,
    searchable_columns: list[str],
) -> pd.DataFrame:
    """Aplica os filtros selecionados na barra lateral."""
    filtered = activities
    for column, values in selections.items():
        if values and column in filtered.columns:
            filtered = filtered[filtered[column].isin(values)]
    # Sem linhas, a redução linha a linha falha nas colunas de texto do pandas 3.
    search_text = search.strip()
    if filtered.empty or not search_text:
        return filtered
    existing = [column for column in searchable_columns if column in filtered.columns]
    if not existing:
        return filtered
    matches = filtered[existing].apply(
        lambda column: clean_text(column).str.contains(
            search_text, case=False, regex=False, na=False
        )
    )
    return filtered[matches.any(axis=1)]


def add_team_metadata(
    activities: pd.DataFrame, assets: pd.DataFrame | None
) -> pd.DataFrame:
    """Acrescenta metadados da equipe vinculando Login do Técnico a Login."""
    data = activities.copy()
    login_column = find_column(list(data.columns), "Login do Técnico")
    if login_column is None:
        login_column = find_column(list(data.columns), "Login Técnico")

    if login_column and login_column in data.columns:
        source_logins = clean_text(data[login_column])
    else:
        source_logins = pd.Series("", index=data.index, dtype="string")
    resources = (
        clean_text(data["Recurso"])
        if "Recurso" in data.columns
        else pd.Series("", index=data.index, dtype="string")
    )

    asset_index = build_asset_index(assets) if assets is not None else None
    matched_records: list[dict[str, str] | None] = []
    for resource, raw_login in zip(resources, source_logins):
        login_key = normalize_person(raw_login)
        if asset_index is not None and login_key:
            matched_records.append(asset_index.by_login.get(login_key))
        elif asset_index is not None:
            matched_records.append(asset_index.lookup(str(resource)))
        else:
            matched_records.append(None)

    def asset_value(record: dict[str, str] | None, column: str) -> str:
        if not record:
            return ""
        value = str(record.get(column, "")).strip()
        return "" if value.casefold() in EMPTY_VALUES else value

    login_present = is_present(source_logins)
    data["_EquipeLogin"] = [
        (str(raw).strip() if bool(present) else "")
        or asset_value(record, "Login")
        or "Não informado"
        for raw, present, record in zip(source_logins, login_present, matched_records)
    ]
    data["_EquipeTecnico"] = [
        asset_value(record, "Técnico") or str(resource).strip() or "Sem cadastro"
        for resource, record in zip(resources, matched_records)
    ]
    data["_EquipeIdentificador"] = [
        login if login != "Não informado" else (str(resource).strip() or "Não informado")
        for login, resource in zip(data["_EquipeLogin"], resources)
    ]
    for output, column in (
        ("_EquipeMonitor", "Monitor"),
        ("_EquipeBase", "Base"),
        ("_EquipeSituacao", "Situação"),
    ):
        if output == "_EquipeMonitor" and column in data.columns:
            source_monitors = clean_text(data[column])
            monitor_present = is_present(source_monitors)
            data[output] = [
                (str(monitor).strip() if bool(present) else "")
                or asset_value(record, column)
                or "Sem cadastro"
                for monitor, present, record in zip(
                    source_monitors, monitor_present, matched_records
                )
            ]
        else:
            data[output] = [
                asset_value(record, column) or "Sem cadastro"
                for record in matched_records
            ]
    return data








def technician_monitor_lookup() -> dict[str, str]:
    assets = load_assets(ASSETS_FILE.read_bytes())
    lookup: dict[str, str] = {}
    for _, row in assets.iterrows():
        monitor = str(row.get("Monitor", "")).strip()
        if not monitor:
            continue
        for column in ("RE", "Login", "Técnico"):
            key = normalize_header(str(row.get(column, "")).strip())
            if key:
                lookup[key] = monitor
    return lookup


from dataclasses import dataclass


@dataclass(frozen=True)
class BaseDiariaPreparada:
    """Base diária carregada e preparada, compartilhada entre as páginas."""

    uploaded_file: Any
    source_name: str
    data: pd.DataFrame
    contract_column: str | None
    baixa_column: str | None
    filtrada: pd.DataFrame
    selecoes_equipe: dict[str, Any]
    contratos_vazios_removidos: int

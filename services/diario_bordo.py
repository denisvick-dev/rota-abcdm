"""Diário de Bordo: leitura e gravação da planilha mensal (Google Sheets).

O índice das tabelas é o **número da linha na planilha**. A gravação usa esse
número e escreve só as células alteradas, então dois lançamentos simultâneos
não se apagam e um RE repetido não altera a linha de outro técnico.
"""

from __future__ import annotations

import calendar
import unicodedata
from datetime import date
from typing import NamedTuple

import gspread
import pandas as pd
import streamlit as st
from gspread.exceptions import WorksheetNotFound
from gspread.utils import rowcol_to_a1

SPREADSHEET_URL = (
    "https://docs.google.com/spreadsheets/d/1cczU9zFmfylM7NnG-RR07wJXMIReUdxZU-GXqS4CMw8/edit"
)

COLUNAS_OBRIGATORIAS = ["RE", "Técnico", "Monitor"]
COLUNAS_EQUIPE = ["Login", *COLUNAS_OBRIGATORIAS]

MESES = (
    "Janeiro",
    "Fevereiro",
    "Março",
    "Abril",
    "Maio",
    "Junho",
    "Julho",
    "Agosto",
    "Setembro",
    "Outubro",
    "Novembro",
    "Dezembro",
)
#: Meses com aba própria no Diário: dezembro/2026 a dezembro/2027.
PERIODOS = {
    f"{MESES[mes - 1]} {ano}": (ano, mes)
    for ano, mes in [(2026, 12), *((2027, mes) for mes in range(1, 13))]
}


class Status(NamedTuple):
    sigla: str
    fundo: str
    texto: str


STATUS = {
    "ATIVO": Status("T", "#DCFCE7", "#166534"),
    "FALTA": Status("F", "#FEE2E2", "#B91C1C"),
    "ATESTADO": Status("AT", "#FEF3C7", "#B45309"),
    "FOLGA": Status("FO", "#DBEAFE", "#1D4ED8"),
    "FÉRIAS": Status("FE", "#CCFBF1", "#0F766E"),
    "LICENÇA": Status("LC", "#FFEDD5", "#C2410C"),
    "SUSPENSÃO": Status("SU", "#F1F5F9", "#475569"),
    "TREINAMENTO": Status("TR", "#EDE9FE", "#6D28D9"),
    "INOP.": Status("INOP.", "#FFE4E6", "#BE123C"),
}


class PlanilhaAlterada(ValueError):
    """As linhas da planilha mudaram de lugar desde a última leitura."""


def _sem_acento(valor: str) -> str:
    decomposto = unicodedata.normalize("NFKD", valor.strip().upper())
    return "".join(letra for letra in decomposto if not unicodedata.combining(letra))


_STATUS_POR_CHAVE = {_sem_acento(nome): nome for nome in STATUS}


def padronizar_status(valor: object) -> str:
    """``ferias`` → ``FÉRIAS``; textos desconhecidos ficam como estão."""
    texto = str(valor).strip()
    return _STATUS_POR_CHAVE.get(_sem_acento(texto), texto)


# ── Leitura ────────────────────────────────────────────────────────────────


@st.cache_resource(show_spinner=False)
def abrir_planilha() -> gspread.Spreadsheet:
    cliente = gspread.service_account_from_dict(dict(st.secrets["gcp_service_account"]))
    return cliente.open_by_url(SPREADSHEET_URL)


@st.cache_data(ttl=30, show_spinner="Lendo a planilha…")
def ler_aba(nome_aba: str) -> list[list[str]]:
    return abrir_planilha().worksheet(nome_aba).get_all_values()


def montar_tabela(valores: list[list[str]]) -> pd.DataFrame:
    """Tabela da aba, só com linhas de técnicos e índice = linha na planilha."""
    if not valores:
        raise ValueError("A aba está vazia.")
    colunas = [str(coluna).strip() for coluna in valores[0]]
    faltando = [coluna for coluna in COLUNAS_OBRIGATORIAS if coluna not in colunas]
    if faltando:
        raise ValueError("Colunas obrigatórias ausentes: " + ", ".join(faltando))

    tabela = pd.DataFrame(valores[1:], columns=colunas, dtype=str)
    tabela.index = range(2, len(tabela) + 2)
    # Colunas sem título ou repetidas são anotações, não dias do mês.
    tabela = tabela.loc[:, [nome != "" for nome in colunas]]
    tabela = tabela.loc[:, ~tabela.columns.duplicated()].fillna("")
    tabela = tabela.apply(lambda coluna: coluna.str.strip())
    tabela["RE"] = tabela["RE"].str.replace(r"\.0$", "", regex=True)
    for dia in colunas_de_dias(tabela):
        tabela[dia] = tabela[dia].map(padronizar_status)
    return tabela.loc[tabela[colunas_da_equipe(tabela)].ne("").any(axis=1)]


def carregar_planilha(nome_aba: str) -> pd.DataFrame:
    return montar_tabela(ler_aba(nome_aba))


def colunas_da_equipe(tabela: pd.DataFrame) -> list[str]:
    return [coluna for coluna in tabela.columns if coluna in COLUNAS_EQUIPE]


def colunas_de_dias(tabela: pd.DataFrame) -> list[str]:
    return [coluna for coluna in tabela.columns if coluna not in COLUNAS_EQUIPE]


def filtrar_equipe(tabela: pd.DataFrame, monitores: list[str], busca: str) -> pd.DataFrame:
    """Recorte por monitor e por parte do nome ou do RE."""
    if monitores:
        tabela = tabela.loc[tabela["Monitor"].isin(monitores)]
    termo = _sem_acento(busca)
    if termo:
        texto = (tabela["Técnico"] + " " + tabela["RE"]).map(_sem_acento)
        tabela = tabela.loc[texto.str.contains(termo, regex=False)]
    return tabela


def resumo_por_tecnico(tabela: pd.DataFrame) -> pd.DataFrame:
    """Quantos dias cada técnico teve em cada status lançado."""
    dias = tabela[colunas_de_dias(tabela)]
    resumo = tabela[colunas_da_equipe(tabela)].copy()
    lancados = [valor for valor in pd.unique(dias.to_numpy().ravel()) if valor]
    ordem = [*(s for s in STATUS if s in lancados), *sorted(set(lancados) - set(STATUS))]
    for status in ordem:
        resumo[status] = dias.eq(status).sum(axis=1)
    resumo["Dias lançados"] = dias.ne("").sum(axis=1)
    return resumo


# ── Gravação ───────────────────────────────────────────────────────────────


def gravar_status(nome_aba: str, equipe: pd.DataFrame, dia: str, status: str) -> int:
    """Grava ``status`` em ``dia`` para as linhas de ``equipe``; devolve quantas.

    Relê a aba antes de escrever: se alguém inseriu, removeu ou ordenou linhas,
    nada é gravado e :class:`PlanilhaAlterada` pede para recarregar.
    """
    if equipe.empty:
        return 0
    aba = abrir_planilha().worksheet(nome_aba)
    valores = aba.get_all_values()
    atual = montar_tabela(valores)
    identidade = ["RE", "Técnico"]
    confere = (
        dia in atual.columns
        and equipe.index.isin(atual.index).all()
        and atual.loc[equipe.index, identidade].equals(equipe[identidade])
    )
    if not confere:
        ler_aba.clear()
        raise PlanilhaAlterada(
            "A planilha mudou desde a última leitura. Os dados foram recarregados; "
            "confira e lance de novo."
        )
    coluna = [str(titulo).strip() for titulo in valores[0]].index(dia) + 1
    aba.batch_update(
        [
            {"range": rowcol_to_a1(int(linha), coluna), "values": [[status]]}
            for linha in equipe.index
        ]
    )
    ler_aba.clear()
    return len(equipe)


# ── Abas mensais ───────────────────────────────────────────────────────────


def periodo_atual(hoje: date) -> str:
    """Aba do mês corrente ou a mais próxima disponível."""
    nome = f"{MESES[hoje.month - 1]} {hoje.year}"
    if nome in PERIODOS:
        return nome
    return list(PERIODOS)[-1 if hoje.year > 2027 else 0]


def dias_do_mes(ano: int, mes: int) -> list[str]:
    """Títulos das colunas: ``1/dez.``, ``2/dez.``…"""
    abreviado = f"{MESES[mes - 1][:3].lower()}."
    return [f"{dia}/{abreviado}" for dia in range(1, calendar.monthrange(ano, mes)[1] + 1)]


def _equipe_cadastrada(mes: int) -> pd.DataFrame:
    """Equipe da aba do mesmo mês (sem ano) ou da primeira que existir."""
    for nome_aba in dict.fromkeys([MESES[mes - 1], *MESES]):
        try:
            tabela = carregar_planilha(nome_aba)
        except WorksheetNotFound:
            continue
        return tabela[colunas_da_equipe(tabela)]
    raise ValueError("Nenhuma aba mensal foi encontrada para copiar a equipe.")


def criar_aba_mensal(nome_aba: str) -> None:
    """Cria a aba do período com a equipe cadastrada e os dias em branco."""
    ano, mes = PERIODOS[nome_aba]
    equipe = _equipe_cadastrada(mes)
    dias = dias_do_mes(ano, mes)
    valores = [
        [*equipe.columns, *dias],
        *([*linha, *[""] * len(dias)] for linha in equipe.to_numpy().tolist()),
    ]
    aba = abrir_planilha().add_worksheet(nome_aba, rows=len(valores) + 1, cols=len(valores[0]))
    aba.batch_update([{"range": "A1", "values": valores}])
    aba.format("1:1", {"textFormat": {"bold": True}})
    aba.freeze(rows=1, cols=len(equipe.columns))
    ler_aba.clear()


def carregar_ou_criar(nome_aba: str) -> pd.DataFrame:
    try:
        return carregar_planilha(nome_aba)
    except WorksheetNotFound:
        criar_aba_mensal(nome_aba)
        return carregar_planilha(nome_aba)


def criar_abas_que_faltam() -> list[str]:
    """Cria as abas de :data:`PERIODOS` que ainda não existem."""
    existentes = {aba.title for aba in abrir_planilha().worksheets()}
    novas = [nome for nome in PERIODOS if nome not in existentes]
    for nome in novas:
        criar_aba_mensal(nome)
    return novas

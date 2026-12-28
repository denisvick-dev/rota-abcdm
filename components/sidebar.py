"""Barra lateral: marca, menu, arquivo enviado e filtros."""

from __future__ import annotations

from typing import NamedTuple

import pandas as pd
import streamlit as st
from streamlit.errors import StreamlitPageNotFoundError

from services.atividades import entity_set

PAGINAS = (
    ("streamlit_app.py", "Início", ":material/home:"),
    ("pages/2_Volumetria.py", "Volumetria", ":material/analytics:"),
    ("pages/3_Quebra.py", "Quebra Geral", ":material/report_problem:"),
    ("pages/4_Diário_de_Bordo.py", "Diário de Bordo", ":material/event_note:"),
)

FILTROS = {
    "Monitor": "_EquipeMonitor",
    "Técnico": "_EquipeTecnico",
    "Cidade": "Cidade",
    "Base": "_EquipeBase",
    "Situação do técnico": "_EquipeSituacao",
}
TODAS_AS_DATAS = "Todas as datas"

_ARQUIVO = "arquivo_enviado"
_ENVIO = "envio_numero"


class ArquivoEnviado(NamedTuple):
    """Arquivo guardado na sessão para valer em todas as páginas."""

    nome: str
    conteudo: bytes


def render_menu() -> None:
    with st.sidebar:
        st.markdown('<p class="marca">Painel ABCDM</p>', unsafe_allow_html=True)
        for caminho, rotulo, icone in PAGINAS:
            try:
                st.page_link(caminho, label=rotulo, icon=icone, width="stretch")
            except StreamlitPageNotFoundError:  # página aberta isolada (testes)
                st.caption(rotulo)


def _chave_do_envio() -> str:
    # Trocar a chave é o único jeito de esvaziar o campo de upload por código.
    return f"upload_{st.session_state.get(_ENVIO, 0)}"


def _guardar_arquivo() -> None:
    enviado = st.session_state.get(_chave_do_envio())
    if enviado is None:
        st.session_state.pop(_ARQUIVO, None)
    else:
        st.session_state[_ARQUIVO] = ArquivoEnviado(enviado.name, enviado.getvalue())


def descartar_arquivo() -> None:
    """Volta para a planilha sincronizada."""
    st.session_state.pop(_ARQUIVO, None)
    st.session_state[_ENVIO] = st.session_state.get(_ENVIO, 0) + 1


def render_upload() -> ArquivoEnviado | None:
    """Campo de upload; devolve o arquivo em uso, mesmo após trocar de página."""
    with st.sidebar:
        # Sem filtro de extensão: downloads do Drive podem vir sem ela, e o
        # formato é reconhecido pelo conteúdo.
        st.file_uploader(
            "Arquivo CSV, XLSX ou XLSM",
            key=_chave_do_envio(),
            on_change=_guardar_arquivo,
            help="Usado em todas as páginas no lugar da planilha sincronizada.",
        )
        arquivo = st.session_state.get(_ARQUIVO)
        if arquivo is not None:
            st.caption(f"Em uso: {arquivo.nome}")
            st.button(
                "Voltar à planilha sincronizada",
                icon=":material/undo:",
                on_click=descartar_arquivo,
                width="stretch",
            )
    return arquivo


def arquivo_em_uso() -> ArquivoEnviado | None:
    """Arquivo enviado guardado na sessão, se houver (sem desenhar a barra)."""
    return st.session_state.get(_ARQUIVO)


def _opcoes(activities: pd.DataFrame, coluna: str) -> list[str]:
    return sorted(entity_set(activities, coluna)) if coluna in activities.columns else []


def render_filtros(activities: pd.DataFrame, datas: list[str]) -> dict[str, list[str]]:
    """Filtros da base (coluna → valores), mantidos ao trocar de página.

    ``datas`` vem em ordem cronológica; a mais recente é a escolha inicial.
    """
    selecao: dict[str, list[str]] = {}
    with st.sidebar:
        st.markdown('<p class="secao-lateral">Filtros</p>', unsafe_allow_html=True)
        if len(datas) > 1:
            opcoes = [*reversed(datas), TODAS_AS_DATAS]
            data = st.selectbox("Data", opcoes, key="filtro_data", persist_state="session")
            if data != TODAS_AS_DATAS:
                selecao["Data"] = [str(data)]
        for rotulo, coluna in FILTROS.items():
            opcoes = _opcoes(activities, coluna)
            if len(opcoes) < 2:
                continue
            valores = st.multiselect(
                rotulo,
                opcoes,
                key=f"filtro_{coluna}",
                placeholder="Todos",
                persist_state="session",
            )
            if valores:
                selecao[coluna] = valores
    return selecao

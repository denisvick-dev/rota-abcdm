"""Sidebar corporativa do Painel ABCDM (marca, tema, upload e filtros)."""

from __future__ import annotations

import pandas as pd
import streamlit as st
from services.atividades import EMPTY_VALUES
from services.atividades import TEAM_FILTERS




from components.componentes import PORTAL_FONT_THEMES


def render_team_filters(
    activities: pd.DataFrame, assets_available: bool
) -> dict[str, list[str]]:
    """Filtros comuns para acompanhar a rota por equipe, cadastro e login."""
    selected: dict[str, list[str]] = {}
    with st.sidebar:
        st.header("Filtros da equipe")
        for label, column in TEAM_FILTERS.items():
            if not assets_available and column != "_EquipeLogin":
                continue
            options = sorted(
                value
                for value in activities[column].dropna().astype(str).unique()
                if value.strip() and value.casefold() not in EMPTY_VALUES
            )
            if options:
                values = st.multiselect(
                    label,
                    options,
                    key=f"equipe_{column}",
                )
                if values:
                    selected[column] = values
        if not assets_available:
            st.caption("Lista de ativos indisponível; filtros cadastrais não aparecem.")
    return selected


def render_upload_sidebar():
    """Sidebar das páginas compartilhadas: arquivo de atividades enviado manualmente."""
    with st.sidebar:
        st.subheader("Base de dados", icon=":material/upload_file:")
        st.caption("O mesmo arquivo é usado nas duas abas.")
        uploaded_file = st.file_uploader(
            "Arquivo CSV ou XLSX",
            type=["csv", "xlsx"],
            help="Selecione o arquivo de atividades para usar em Atividades e em Acompanhamento e projeção.",
            key="shared_activities_csv",
        )
    return uploaded_file


def render_sidebar_brand() -> None:
    """Marca do portal no topo da sidebar (espelho do Painel TOTALE)."""
    with st.sidebar:
        st.header("Painel ABCDM", icon=":material/dashboard:")
        st.caption("Navegação operacional")


def render_sidebar_theme_selector() -> str:
    """Seletor de tipografia do portal; devolve o tema escolhido."""
    font_theme_name = st.sidebar.selectbox(
        "Tipografia do portal",
        list(PORTAL_FONT_THEMES),
        index=0,
        key="portal_font_theme",
        help="Aplica a combinação escolhida a títulos, textos, tabelas e indicadores numéricos.",
    )
    return font_theme_name


def render_sidebar_footer_info() -> None:
    """Rodapé discreto da sidebar corporativa."""
    st.sidebar.caption("ABCDM · TOTALE")

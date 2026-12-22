"""Sidebar corporativa do Painel ABCDM (marca, tema, upload e filtros)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from components.componentes import PORTAL_FONT_THEMES
from services.atividades import EMPTY_VALUES, TEAM_FILTERS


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
        # Sem restrição de tipos: arquivos sem extensão (ex.: download do
        # Google Drive) são aceitos e o formato é detectado pelo conteúdo
        # em load_activities (CSV/XLSX/XLSM).
        uploaded_file = st.file_uploader(
            "Arquivo CSV, XLSX ou XLSM",
            help="Base diária em CSV, XLSX ou XLSM (sem extensão também vale).",
            key="shared_activities_csv",
        )
    return uploaded_file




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


def tema_tipografia_atual() -> str:
    """Tema de tipografia persistido na sessão (definido na Home)."""
    return str(
        st.session_state.get("portal_font_theme") or next(iter(PORTAL_FONT_THEMES))
    )

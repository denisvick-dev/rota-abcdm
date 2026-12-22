"""Sidebar corporativa do Painel ABCDM (marca, tema, upload e filtros)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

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
        st.caption("O mesmo arquivo é usado em Atividades e Produção do dia.")
        # Sem restrição de tipos: arquivos sem extensão (ex.: download do
        # Google Drive) são aceitos e o formato é detectado pelo conteúdo
        # em load_activities (CSV/XLSX/XLSM).
        uploaded_file = st.file_uploader(
            "Arquivo CSV, XLSX ou XLSM",
            help="Base diária em CSV, XLSX ou XLSM (sem extensão também vale).",
            key="shared_activities_csv",
        )
    return uploaded_file

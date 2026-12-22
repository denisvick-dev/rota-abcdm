"""Sidebar corporativa do Painel ABCDM (marca, tema, upload e filtros)."""

from __future__ import annotations

import pandas as pd
import streamlit as st
from streamlit.errors import StreamlitPageNotFoundError

from services.atividades import EMPTY_VALUES, TEAM_FILTERS


def render_sidebar_brand() -> None:
    """Identidade visual compacta exibida no topo de todas as páginas."""
    with st.sidebar:
        st.markdown(
            """
            <div class="totale-sidebar-brand">
              <div class="totale-sidebar-brand-mark" aria-hidden="true">A</div>
              <div>
                <div class="totale-sidebar-brand-name">Painel ABCDM</div>
                <div class="totale-sidebar-brand-subtitle">Central de Operações</div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def _abrir_pagina(caminho: str) -> None:
    """Troca de página pela API nativa, sem construir URLs manualmente."""
    try:
        st.switch_page(caminho)
    except StreamlitPageNotFoundError:
        st.caption("A página será aberta pelo menu lateral.")


def render_sidebar_navigation() -> None:
    """Navegação principal com nomes e ícones padronizados."""
    with st.sidebar:
        st.markdown(
            """
            <div class="totale-sidebar-section totale-sidebar-navigation">
              <div class="totale-sidebar-section-title">
                <span class="totale-sidebar-section-icon">NAV</span>
                <span>Menu principal</span>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button(
            "Início",
            icon=":material/home:",
            key="nav_inicio",
            width="stretch",
        ):
            _abrir_pagina("streamlit_app.py")
        if st.button(
            "Volumetria",
            icon=":material/analytics:",
            key="nav_volumetria",
            width="stretch",
        ):
            _abrir_pagina("pages/2_Volumetria.py")
        if st.button(
            "Quebra Geral",
            icon=":material/report_problem:",
            key="nav_quebra",
            width="stretch",
        ):
            _abrir_pagina("pages/3_Quebra.py")
        if st.button(
            "Diário de Bordo",
            icon=":material/event_note:",
            key="nav_diario",
            width="stretch",
        ):
            _abrir_pagina("pages/4_Diário_de_Bordo.py")


def render_team_filters(
    activities: pd.DataFrame, assets_available: bool
) -> dict[str, list[str]]:
    """Filtros comuns para acompanhar a rota por equipe, cadastro e login."""
    selected: dict[str, list[str]] = {}
    with st.sidebar:
        st.markdown(
            '<div class="totale-sidebar-section">'
            '<div class="totale-sidebar-section-title">'
            '<span class="totale-sidebar-section-icon">FIL</span>'
            '<span>Filtros da equipe</span>'
            "</div>"
            "</div>",
            unsafe_allow_html=True,
        )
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
        st.markdown(
            '<div class="totale-sidebar-section">'
            '<div class="totale-sidebar-section-title">'
            '<span class="totale-sidebar-section-icon">'
            '<span aria-hidden="true">↥</span>'
            '</span>'
            '<span>Base de dados</span>'
            "</div>"
            '<p class="totale-sidebar-section-caption">'
            "Arquivo compartilhado por todas as análises"
            "</p>"
            "</div>",
            unsafe_allow_html=True,
        )
        # Sem restrição de tipos: arquivos sem extensão (ex.: download do
        # Google Drive) são aceitos e o formato é detectado pelo conteúdo
        # em load_activities (CSV/XLSX/XLSM).
        uploaded_file = st.file_uploader(
            "Arquivo CSV, XLSX ou XLSM",
            help="Base diária em CSV, XLSX ou XLSM (sem extensão também vale).",
            key="shared_activities_csv",
        )
    return uploaded_file

"""Entrypoint do Painel ABCDM.

Espelha a arquitetura do Painel TOTALE (denisvick-dev/painel-totale): a
navegação é declarada em ``config/navegacao.py`` (fonte única), a sidebar
corporativa fica em ``components/sidebar.py``, os componentes visuais em
``components/componentes.py``/``graficos.py``, as páginas em ``pages/`` e o
acesso aos dados da base diária em ``services/``.
"""

from __future__ import annotations

from zipfile import BadZipFile

import pandas as pd
import streamlit as st
from openpyxl.utils.exceptions import InvalidFileException

from components.componentes import aplicar_estilo_totale
from components.sidebar import (
    render_sidebar_brand,
    render_sidebar_footer_info,
    render_sidebar_theme_selector,
    render_team_filters,
    render_upload_sidebar,
)
from config.navegacao import PAGINAS, resolver_render_pagina
from services.base_diaria import (
    BaseDiariaPreparada,
    REQUIRED_COLUMNS,
    add_team_metadata,
    filter_activities,
    load_activities,
    load_asset_snapshot,
    prepare_activities,
)


def _preparar_contexto(uploaded_file) -> BaseDiariaPreparada:
    """Carrega, prepara e filtra a base diária uma única vez por execução."""
    try:
        activities = load_activities(uploaded_file.getvalue(), uploaded_file.name)
    except (
        UnicodeDecodeError,
        pd.errors.ParserError,
        pd.errors.EmptyDataError,
        InvalidFileException,
        BadZipFile,
        ValueError,
    ) as error:
        st.error(f"Não foi possível interpretar o arquivo enviado: {error}")
        st.stop()

    missing_columns = [column for column in REQUIRED_COLUMNS if column not in activities]
    if missing_columns:
        st.error(
            "O arquivo não contém todas as colunas necessárias para o painel: "
            + ", ".join(missing_columns)
        )
        st.stop()

    prepared = prepare_activities(activities)
    data = prepared.data
    team_assets = load_asset_snapshot()
    data = add_team_metadata(data, team_assets)
    team_selections = render_team_filters(data, team_assets is not None)
    filtrada = filter_activities(data, team_selections, "", [])

    return BaseDiariaPreparada(
        uploaded_file=uploaded_file,
        source_name=uploaded_file.name,
        data=data,
        contract_column=prepared.contract_column,
        baixa_column=prepared.baixa_column,
        filtrada=filtrada,
        selecoes_equipe=dict(team_selections),
        contratos_vazios_removidos=prepared.removed_empty_contracts,
    )


def main() -> None:
    st.set_page_config(
        page_title="Painel ABCDM",
        page_icon=":material/assignment:",
        layout="wide",
    )

    render_sidebar_brand()
    font_theme_name = render_sidebar_theme_selector()
    aplicar_estilo_totale(font_theme_name)

    mapa = {pagina.titulo: pagina for pagina in PAGINAS}
    selected_title = st.sidebar.radio(
        "Navegação",
        [pagina.titulo for pagina in PAGINAS],
        horizontal=False,
        format_func=lambda titulo: f"{mapa[titulo].icone} {titulo}",
        captions=[pagina.descricao for pagina in PAGINAS],
        label_visibility="collapsed",
    )
    render_sidebar_footer_info()

    pagina = mapa[selected_title]
    render = resolver_render_pagina(pagina)

    if not pagina.usa_base_diaria:
        render()
        return

    st.title(pagina.titulo_pagina, icon=pagina.icone)
    st.caption(pagina.descricao_pagina)

    uploaded_file = render_upload_sidebar()
    if uploaded_file is None:
        st.info("Carregue um arquivo CSV ou XLSX pela sidebar para visualizar os dados.")
        st.stop()

    contexto = _preparar_contexto(uploaded_file)
    render(contexto)


if __name__ == "__main__":
    main()

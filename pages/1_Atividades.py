"""Página Atividades (multipage nativa, base operacional do Monitoria).

A base vem do upload da sidebar ou da sincronização automática da
planilha master (``services.sincronizacao``).
"""

import streamlit as st

from app_pages.atividades import render_atividades_page
from components.componentes import (
    aplicar_estilo_totale,
    injetar_style_css,
    render_cabecalho_pagina,
)
from components.sidebar import render_upload_sidebar, tema_tipografia_atual
from services.sincronizacao import obter_contexto_base, verificar_auto_refresh

st.set_page_config(
    page_title="Atividades — Painel ABCDM",
    page_icon=":material/assignment:",
    layout="wide",
)
injetar_style_css()
aplicar_estilo_totale(tema_tipografia_atual())

render_cabecalho_pagina(
    "Painel de atividades ABCDM",
    "Acompanhamento das ordens de serviço da base TOTALE.",
)
verificar_auto_refresh()

contexto = obter_contexto_base(render_upload_sidebar())
if contexto is None:
    st.info("Carregue um arquivo CSV, XLSX ou XLSM pela sidebar para visualizar os dados.")
    st.stop()

render_atividades_page(contexto)

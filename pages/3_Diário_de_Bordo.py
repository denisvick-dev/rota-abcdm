"""Página Diário de Bordo (multipage nativa, base operacional do Monitoria).

Lançamento de status da equipe na planilha mensal (Google Sheets).
Sem auto-refresh para não interromper a edição célula a célula.
"""

import streamlit as st

from app_pages.diario_bordo import render_diario_bordo_page
from components.componentes import aplicar_estilo_totale, injetar_style_css
from components.sidebar import tema_tipografia_atual

st.set_page_config(
    page_title="Diário de Bordo — Painel ABCDM",
    page_icon=":material/event_note:",
    layout="wide",
)
injetar_style_css()
aplicar_estilo_totale(tema_tipografia_atual())

render_diario_bordo_page()

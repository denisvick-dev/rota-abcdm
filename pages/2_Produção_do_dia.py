"""Página Produção do dia (multipage nativa).

Shell em components.layout; projeção da rota + volumetria em
app_pages.producao_dia, nas abas Resumo/Detalhe.
"""

from app_pages.producao_dia import render_producao_page
from components.layout import Pagina, contexto_ou_parar, iniciar_pagina

iniciar_pagina(
    Pagina(
        "Produção do dia",
        ":material/monitoring:",
        "Rota, projeção de O.S. e volumetria da base diária carregada.",
    )
)
render_producao_page(contexto_ou_parar())

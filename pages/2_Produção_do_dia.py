"""Página Produção do dia (multipage nativa).

Shell em components.layout; projeção/acompanhamento da rota em
app_pages.producao_dia, nas abas Resumo/Detalhe. A volumetria do dia
tem página própria (pages/3_Volumetria.py).
"""

from app_pages.producao_dia import render_producao_page
from components.layout import Pagina, contexto_ou_parar, iniciar_pagina

iniciar_pagina(
    Pagina(
        "Produção do dia",
        ":material/monitoring:",
        "Rota e projeção de O.S. da base diária carregada.",
    )
)
render_producao_page(contexto_ou_parar())

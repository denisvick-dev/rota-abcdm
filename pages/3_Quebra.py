"""Página Quebra Geral (multipage nativa).

Shell em components.layout; relatório de quebra em
app_pages.quebra_geral (Contratos = Contrato*, O.S. = Σ Total,
Quebra atual = Σ Improdutivo ÷ Σ (Total − Pendente)).
"""

from app_pages.quebra_geral import render_quebra_geral
from components.layout import (
    Pagina,
    aviso_fonte,
    contexto_ou_parar,
    iniciar_pagina,
)

iniciar_pagina(
    Pagina(
        "Quebra Geral",
        ":material/report_problem:",
        "Matriz executiva, cenários de projeção, causa raiz e fila de backoffice.",
    )
)
contexto = contexto_ou_parar()
datas = aviso_fonte(contexto)
render_quebra_geral(
    contexto.filtrada,
    contexto.source_name,
    selected_date=", ".join(sorted(datas)),
)

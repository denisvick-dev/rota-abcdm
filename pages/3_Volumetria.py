"""Página Volumetria (multipage nativa).

Shell em components.layout; indicadores, comparativo e análises em
app_pages.volumetria (regras em services.volumetria).
"""

from app_pages.volumetria import render_volumetria_page
from components.layout import (
    Pagina,
    aviso_fonte,
    contexto_ou_parar,
    iniciar_pagina,
)

iniciar_pagina(
    Pagina(
        "Volumetria",
        ":material/analytics:",
        "Volumes, status e comparativo das O.S. do dia.",
    )
)
contexto = contexto_ou_parar()
aviso_fonte(contexto)
render_volumetria_page(contexto.uploaded_file)

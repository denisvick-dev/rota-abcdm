"""Página Volumetria (multipage nativa).

Shell em components.layout; indicadores, comparativo e análises em
app_pages.volumetria (regras em services.volumetria). Ao final, a lista
de atividades filtradas (absorvida da antiga página de Atividades).
"""

from app_pages.visao_dia import render_activity_list
from app_pages.volumetria import render_volumetria_page
from components.layout import (
    Pagina,
    aviso_fonte,
    contexto_ou_parar,
    iniciar_pagina,
    secao,
)

iniciar_pagina(
    Pagina(
        "Volumetria",
        ":material/analytics:",
        "Volumes, status e comparativo das O.S. do dia.",
    )
)
contexto = contexto_ou_parar()
datas = aviso_fonte(contexto)
render_volumetria_page(contexto.uploaded_file)

secao(
    "Atividades filtradas",
    "Base preparada com os filtros da sidebar (técnico, status, baixa), "
    "com download do recorte em CSV.",
)
render_activity_list(
    contexto.filtrada,
    len(datas) > 1,
    contexto.contract_column,
    contexto.baixa_column,
)

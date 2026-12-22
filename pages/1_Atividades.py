"""Página Atividades (multipage nativa).

Shell em components.layout; regras/conteúdo em app_pages.atividades
(resumo, detalhes de equipe/operação e aba Quebra geral).
"""

from app_pages.atividades import render_atividades_page
from components.layout import Pagina, contexto_ou_parar, iniciar_pagina

iniciar_pagina(
    Pagina(
        "Painel de atividades ABCDM",
        ":material/assignment:",
        "Acompanhamento das ordens de serviço da base TOTALE.",
        titulo_config="Atividades — Painel ABCDM",
    )
)
render_atividades_page(contexto_ou_parar())

"""Página Diário de Bordo (multipage nativa).

Lançamento de status da equipe na planilha mensal (Google Sheets).
Sem upload/auto-refresh para não interromper a edição célula a célula.
"""

from app_pages.diario_bordo import render_diario_bordo_page
from components.layout import Pagina, iniciar_pagina

iniciar_pagina(
    Pagina(
        "Diário de Bordo",
        ":material/event_note:",
        "Lançamento de status da equipe — clique na célula para editar.",
    ),
    auto_refresh=False,
)
render_diario_bordo_page()

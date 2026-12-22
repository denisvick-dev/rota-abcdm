"""Fonte única da navegação do portal ABCDM.

Espelho de ``config/navegacao.py`` do Painel TOTALE: cada página do portal é
declarada uma única vez em :data:`PAGINAS` (título, ícone, grupo/área e
descrição) e o menu lateral + o despacho do entrypoint consomem exatamente
essa lista.
"""

from __future__ import annotations

from dataclasses import dataclass
from importlib import import_module
from typing import Callable

GRUPO_OPERACAO = "Operação"
GRUPO_PRODUCAO = "Produção"
GRUPO_EQUIPE = "Equipe"


@dataclass(frozen=True)
class PaginaPortal:
    """Metadados de uma página do portal (menu, ícone, grupo e descrição)."""

    id: str
    titulo: str
    icone: str
    grupo: str
    descricao: str
    titulo_pagina: str
    descricao_pagina: str
    modulo: str = ""
    funcao: str = ""
    usa_base_diaria: bool = True

    @property
    def caminho(self) -> str:
        """Caminho relativo do arquivo da página (``pages/<id>.py``)."""
        return f"pages/{self.id}.py"


#: Todas as páginas do portal, na ordem em que aparecem dentro de cada grupo.
PAGINAS: tuple[PaginaPortal, ...] = (
    # ── Operação ─────────────────────────────────────────────────────────
    PaginaPortal(
        id="atividades",
        titulo="Atividades",
        icone=":material/assignment:",
        grupo=GRUPO_OPERACAO,
        descricao="Ordens de serviço e quebra geral",
        titulo_pagina="Painel de atividades ABCDM",
        descricao_pagina="Acompanhamento das ordens de serviço da base TOTALE.",
        modulo="pages.atividades",
        funcao="render_atividades_page",
    ),
    # ── Produção ─────────────────────────────────────────────────────────
    PaginaPortal(
        id="producao_dia",
        titulo="Produção do dia",
        icone=":material/monitoring:",
        grupo=GRUPO_PRODUCAO,
        descricao="Rota, projeção e volumetria",
        titulo_pagina="Produção do dia",
        descricao_pagina="Rota, projeção de O.S. e volumetria da base diária carregada.",
        modulo="pages.producao_dia",
        funcao="render_producao_page",
    ),
    # ── Equipe ───────────────────────────────────────────────────────────
    PaginaPortal(
        id="diario_bordo",
        titulo="Diário de Bordo",
        icone=":material/event_note:",
        grupo=GRUPO_EQUIPE,
        descricao="Status diário da equipe",
        titulo_pagina="",
        descricao_pagina="",
        modulo="pages.diario_bordo",
        funcao="render_diario_bordo_page",
        usa_base_diaria=False,
    ),
)


def mapa_de_navegacao() -> dict[str, PaginaPortal]:
    """Mapa título -> página, consumido pelo menu lateral do entrypoint."""
    return {pagina.titulo: pagina for pagina in PAGINAS}


def resolver_render_pagina(pagina: PaginaPortal) -> Callable:
    """Importa e devolve a função de renderização da página (lazy)."""
    modulo = import_module(pagina.modulo)
    return getattr(modulo, pagina.funcao)

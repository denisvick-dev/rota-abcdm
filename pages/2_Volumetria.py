"""Volumetria: volume do dia por equipe, por técnico e pela escala."""

from __future__ import annotations

import streamlit as st

from components.componentes import Indicador, render_indicadores, render_tabela
from components.layout import base_ou_parar, iniciar_pagina
from services.atividades import format_decimal, format_integer, format_percent
from services.ordens import META_QUEBRA, listar_ordens, totais
from services.volumetria import (
    META_EXECUCAO,
    META_OS_POR_TECNICO,
    comparar_escala,
    por_tecnico,
    tabela_equipes,
    tabela_tecnicos,
)

iniciar_pagina("Volumetria", "Volume e projeção do dia por equipe.", ":material/analytics:")
base = base_ou_parar()
geral = totais(base.ordens)
media = por_tecnico(geral.total, geral.tecnicos)

render_indicadores(
    [
        Indicador(
            "O.S.", format_integer(geral.total), f"{format_integer(geral.contratos)} contratos"
        ),
        Indicador(
            "Execução",
            format_percent(geral.execucao),
            f"meta {META_EXECUCAO:.0%}",
            "green" if geral.execucao >= META_EXECUCAO else "red",
        ),
        Indicador("Projeção", format_integer(geral.projecao), "no fechamento"),
        Indicador("Técnicos", format_integer(geral.tecnicos)),
        Indicador(
            "O.S. por técnico",
            format_decimal(media),
            f"meta {META_OS_POR_TECNICO}",
            "green" if media >= META_OS_POR_TECNICO else "red",
        ),
    ]
)

equipes_tab, tecnicos_tab, escala_tab, atividades_tab = st.tabs(
    ["Equipes", "Técnicos", "Escalados × montados", "Atividades"]
)
with equipes_tab:
    render_tabela(
        tabela_equipes(base.ordens),
        descricao="Volume por monitor com total geral",
        arquivo="volumetria_equipes",
        metas={"Quebra": META_QUEBRA},
    )
with tecnicos_tab:
    render_tabela(
        tabela_tecnicos(base.ordens),
        descricao="Volume por técnico",
        arquivo="volumetria_tecnicos",
        metas={"Quebra": META_QUEBRA},
        altura=560,
    )
with escala_tab:
    montados = st.number_input(
        "Técnicos montados",
        min_value=0,
        value=None,
        placeholder=str(geral.tecnicos),
        key="tecnicos_montados",
        persist_state="session",
        width=220,
        help="Quantos técnicos saíram de fato, para comparar com os que estão na base.",
    )
    render_tabela(
        comparar_escala(geral, geral.tecnicos if montados is None else int(montados)),
        descricao="Média por técnico escalado e por técnico montado",
    )
with atividades_tab:
    render_tabela(
        listar_ordens(base.ordens),
        descricao="Todas as O.S. do recorte",
        arquivo="atividades",
        altura=560,
    )

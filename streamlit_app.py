"""Main (Home) do Painel ABCDM (multipage nativa).

Shell em components.layout. Mostra o status da sincronização automática da
planilha master (services.sincronizacao), os KPIs do dia e a visão geral
da base sincronizada (app_pages.visao_dia — torre de controle e overview,
absorvidos da antiga página de Atividades), além dos atalhos para
Volumetria, Quebra Geral e Diário de Bordo.
"""

from __future__ import annotations

import streamlit as st

from app_pages.visao_dia import render_overview, render_torre_controle_dia
from components.layout import (
    Pagina,
    cartao_pagina,
    grade_kpis,
    iniciar_pagina,
    secao,
)
from services.atividades import format_integer
from services.base_diaria import count_orders
from services.sincronizacao import (
    obter_contexto_base,
    sincronizacao_configurada,
    sincronizar_base_master,
    ultimo_erro_sincronizacao,
)

iniciar_pagina(
    Pagina(
        "Painel ABCDM",
        ":material/assignment:",
        "Controle integrado da operação ABCDM — volumetria, quebra e "
        "diário de bordo.",
        titulo_config="Painel ABCDM",
        sidebar_recolhida=True,
    )
)

contexto = obter_contexto_base(None)
if contexto is not None:
    with st.container(border=True):
        coluna_status, coluna_acao = st.columns([4, 1], vertical_alignment="center")
        with coluna_status:
            st.markdown("**Base sincronizada**")
            st.caption(
                f"{format_integer(len(contexto.data))} registros carregados · "
                f"fonte: {contexto.source_name}"
            )
            st.caption("Painéis prontos — use os cartões abaixo ou o menu lateral.")
        with coluna_acao:
            if st.button(
                "Sincronizar agora",
                icon=":material/sync:",
                width="stretch",
            ):
                sincronizar_base_master(force=True)
                st.rerun()

    filtrada = contexto.filtrada
    status_values = filtrada["Status da Atividade"].str.casefold()
    grade_kpis(
        [
            ("Atividades", format_integer(len(filtrada)), "blue"),
            ("Ordens de serviço (O.S.)", format_integer(count_orders(filtrada)), "navy"),
            (
                "Concluídas",
                format_integer(int(status_values.str.contains("conclu", regex=False).sum())),
                "green",
            ),
            (
                "Pendentes",
                format_integer(int(status_values.eq("pendente").sum())),
                "orange",
            ),
            (
                "Em rota",
                format_integer(int(status_values.eq("em rota").sum())),
                "red",
            ),
        ]
    )

    if filtrada.empty:
        st.info("Nenhuma atividade encontrada com os filtros selecionados.")
    else:
        secao(
            "Visão do dia",
            "Torre de controle e panorama da base sincronizada.",
        )
        render_torre_controle_dia(filtrada)
        render_overview(filtrada)
elif sincronizacao_configurada():
    _erro_sync = ultimo_erro_sincronizacao()
    st.warning(
        "Não foi possível baixar a planilha master ainda."
        + (f" Motivo: {_erro_sync}" if _erro_sync else "")
    )
    st.info(
        "Checklist: 1) `planilha_master.google_drive_file_id` = arquivo do "
        "Google Drive compartilhado publicamente (ou `planilha_master.url`); "
        "2) se o link pedir login TOTALE, preencha "
        "`microsoft_graph.tenant_id/client_id/client_secret` com um app do "
        "Entra ID (Files.Read.All); 3) ou faça upload manual nas páginas de dados."
    )
else:
    st.info(
        "Configure a sincronização nos secrets "
        "(`planilha_master.google_drive_file_id` ou `planilha_master.url`) "
        "ou faça upload do arquivo nas páginas de dados."
    )

coluna1, coluna2, coluna3 = st.columns(3)
with coluna1:
    cartao_pagina(
        "Volumetria",
        "Volumes, comparativo e projeção final do dia.",
        "pages/2_Volumetria.py",
        ":material/analytics:",
    )
with coluna2:
    cartao_pagina(
        "Quebra Geral",
        "Matriz executiva, cenários, causa raiz e backoffice.",
        "pages/3_Quebra.py",
        ":material/report_problem:",
    )
with coluna3:
    cartao_pagina(
        "Diário de Bordo",
        "Status da equipe em campo.",
        "pages/4_Diário_de_Bordo.py",
        ":material/event_note:",
    )

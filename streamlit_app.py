"""Home do Painel ABCDM (multipage nativa).

Shell em components.layout. Mostra o status da sincronização automática da
planilha master (services.sincronizacao) e atalhos para as páginas em
pages/ (navegação automática do Streamlit). As páginas de dados obtêm a
base do upload manual da sidebar ou da sincronização/cache.
"""

from __future__ import annotations

import streamlit as st

from components.layout import Pagina, cartao_pagina, iniciar_pagina
from services.atividades import format_integer
from services.sincronizacao import (
    fonte_base_sincronizada,
    sincronizacao_configurada,
    sincronizar_base_master,
    ultimo_erro_sincronizacao,
)

iniciar_pagina(
    Pagina(
        "Painel ABCDM",
        ":material/assignment:",
        "Controle integrado da operação ABCDM — atividades, produção, volumetria, "
        "quebra e diário de bordo.",
        titulo_config="Painel ABCDM",
        sidebar_recolhida=True,
    )
)

df_base = sincronizar_base_master()
if df_base is not None and not df_base.empty:
    with st.container(border=True):
        coluna_status, coluna_acao = st.columns([4, 1], vertical_alignment="center")
        with coluna_status:
            st.markdown("**Base sincronizada**")
            st.caption(
                f"{format_integer(len(df_base))} registros carregados · "
                f"fonte: {fonte_base_sincronizada()}"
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
        "Atividades",
        "Ordens de serviço e torre de controle do dia.",
        "pages/1_Atividades.py",
        ":material/assignment:",
    )
with coluna2:
    cartao_pagina(
        "Produção do dia",
        "Rota e projeção de O.S.",
        "pages/2_Produção_do_dia.py",
        ":material/monitoring:",
    )
with coluna3:
    cartao_pagina(
        "Volumetria",
        "Volumes, comparativo e projeção final do dia.",
        "pages/3_Volumetria.py",
        ":material/analytics:",
    )

coluna4, coluna5 = st.columns(2)
with coluna4:
    cartao_pagina(
        "Quebra Geral",
        "Matriz executiva, cenários, causa raiz e backoffice.",
        "pages/4_Quebra.py",
        ":material/report_problem:",
    )
with coluna5:
    cartao_pagina(
        "Diário de Bordo",
        "Status da equipe em campo.",
        "pages/5_Diário_de_Bordo.py",
        ":material/event_note:",
    )

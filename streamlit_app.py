"""Home do Painel ABCDM (multipage nativa, base operacional do Monitoria).

O entrypoint mostra o status da sincronização automática da planilha master
(``services.sincronizacao``) e atalhos para as páginas em ``pages/``
(navegação automática do Streamlit). As páginas de dados obtêm a base do
upload manual da sidebar ou da sincronização/cache.
"""

from __future__ import annotations

import streamlit as st

from components.componentes import (
    aplicar_estilo_totale,
    injetar_style_css,
    render_cabecalho_pagina,
)
from components.sidebar import render_sidebar_theme_selector
from services import sincronizacao
from services.sincronizacao import (
    fonte_base_sincronizada,
    sincronizar_base_master,
    ultimo_erro_sincronizacao,
    verificar_auto_refresh,
)

# Tolerante a checkout parcialmente atualizado (services/sincronizacao.py
# anterior a esta função, ex.: cópia local desatualizada): sem o helper,
# considera configurada apenas a URL direta — atualize o clone para liberar
# também a fonte Google Drive.
sincronizacao_configurada = getattr(
    sincronizacao,
    "sincronizacao_configurada",
    lambda: bool(sincronizacao.url_planilha_master()),
)

st.set_page_config(
    page_title="Painel ABCDM",
    page_icon=":material/assignment:",
    layout="wide",
    initial_sidebar_state="collapsed",
)
injetar_style_css()
aplicar_estilo_totale(render_sidebar_theme_selector())
verificar_auto_refresh()

render_cabecalho_pagina(
    "Painel ABCDM",
    "Controle integrado da operação ABCDM — atividades, produção do dia "
    "e diário de bordo.",
)

df_base = sincronizar_base_master()
if df_base is not None and not df_base.empty:
    with st.container(border=True):
        st.markdown(
            f"""
            <div style="padding: 8px 6px;">
                <div style="font-size: 11px; letter-spacing: 0.18em;
                    text-transform: uppercase; color: #64748B; font-weight: 700;">
                    Sincronização de base
                </div>
                <div style="font-size: 24px; font-weight: 800; color: #012869;
                    margin-top: 4px;">
                    Base sincronizada
                </div>
                <p style="color: #475569; font-size: 14px; margin: 6px 0 0;">
                    {len(df_base)} registros carregados ·
                    fonte: {fonte_base_sincronizada()}
                </p>
                <p style="color: #64748B; font-size: 13px; margin: 12px 0 0;">
                    Painéis prontos — use os cartões abaixo ou o menu lateral.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )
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

if st.button("Sincronizar agora"):
    sincronizar_base_master(force=True)
    st.rerun()

coluna1, coluna2, coluna3 = st.columns(3)
with coluna1:
    with st.container(border=True):
        st.markdown("**Atividades**")
        st.caption("Ordens de serviço e quebra geral.")
        st.page_link(
            "pages/1_Atividades.py",
            label="Acessar",
            icon=":material/assignment:",
        )
with coluna2:
    with st.container(border=True):
        st.markdown("**Produção do dia**")
        st.caption("Rota, projeção e volumetria.")
        st.page_link(
            "pages/2_Produção_do_dia.py",
            label="Acessar",
            icon=":material/monitoring:",
        )
with coluna3:
    with st.container(border=True):
        st.markdown("**Diário de Bordo**")
        st.caption("Status da equipe em campo.")
        st.page_link(
            "pages/3_Diário_de_Bordo.py",
            label="Acessar",
            icon=":material/event_note:",
        )

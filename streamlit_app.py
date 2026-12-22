"""Home do Painel ABCDM (multipage nativa, base operacional do Monitoria).

O entrypoint mostra o status da sincronização automática da planilha master
(``services.sincronizacao``) e atalhos para as páginas em ``pages/``
(navegação automática do Streamlit). As páginas de dados obtêm a base do
upload manual da sidebar ou da sincronização/cache.
"""

from __future__ import annotations

import streamlit as st

from components.componentes import aplicar_estilo_totale, injetar_style_css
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

st.markdown(
    '<h1 style="font-size: 34px; font-weight: 900; color: #012869; '
    'text-align: center; margin-top: 20px; margin-bottom: 5px;">'
    "📊 PAINEL ABCDM</h1>",
    unsafe_allow_html=True,
)
st.markdown(
    '<div style="text-align: center; color: #666; font-size: 14px; '
    'margin-bottom: 25px;">Controle integrado da operação ABCDM · TOTALE</div>',
    unsafe_allow_html=True,
)

df_base = sincronizar_base_master()
if df_base is not None and not df_base.empty:
    with st.container(border=True):
        st.markdown(
            f"""
            <div style="text-align: center; padding: 25px 10px;">
                <h2 style="color: #2e7d32; font-size: 28px; margin-bottom: 10px;">
                    🚀 BASE SINCRONIZADA!
                </h2>
                <p style="color: #444; font-size: 16px; margin-bottom: 20px;">
                    {len(df_base)} registros carregados ·
                    fonte: {fonte_base_sincronizada()}
                </p>
                <div style="display: inline-block; background-color: #e8f5e9;
                    color: #1b5e20; padding: 8px 20px; border-radius: 20px;
                    font-weight: bold; font-size: 14px;">
                    🎯 Painéis prontos — use o menu lateral
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
elif sincronizacao_configurada():
    _erro_sync = ultimo_erro_sincronizacao()
    st.warning(
        "⚠️ Não foi possível baixar a planilha master ainda."
        + (f" Motivo: {_erro_sync}" if _erro_sync else "")
    )
    st.info(
        "Checklist: ① `planilha_master.google_drive_file_id` = arquivo do "
        "Google Drive compartilhado publicamente (ou `planilha_master.url`); "
        "② se o link pedir login TOTALE, preencha "
        "`microsoft_graph.tenant_id/client_id/client_secret` com um app do "
        "Entra ID (Files.Read.All); ③ ou faça upload manual nas páginas de dados."
    )
else:
    st.info(
        "💡 Configure a sincronização nos secrets "
        "(`planilha_master.google_drive_file_id` ou `planilha_master.url`) "
        "ou faça upload do arquivo nas páginas de dados."
    )

if st.button("🔄 Sincronizar agora"):
    sincronizar_base_master(force=True)
    st.rerun()

st.markdown("---")
coluna_esq, coluna_dir = st.columns(2)
with coluna_esq:
    st.page_link(
        "pages/1_Atividades.py",
        label="Atividades — O.S. e Quebra geral",
        icon=":material/assignment:",
    )
    st.page_link(
        "pages/2_Produção_do_dia.py",
        label="Produção do dia — Rota, projeção e volumetria",
        icon=":material/monitoring:",
    )
with coluna_dir:
    st.page_link(
        "pages/3_Diário_de_Bordo.py",
        label="Diário de Bordo — Status da equipe",
        icon=":material/event_note:",
    )

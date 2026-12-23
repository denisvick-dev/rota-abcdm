"""Início do Painel ABCDM: situação do dia e envio do resumo."""

from __future__ import annotations

import base64
import json

import streamlit as st

from components.componentes import (
    AZUL,
    CINZA,
    LARANJA,
    Indicador,
    cor_da_quebra,
    render_barras,
    render_indicadores,
    render_tabela,
)
from components.layout import base_ou_parar, iniciar_pagina
from services.atividades import format_integer, format_percent, is_missing
from services.base_diaria import BaseDiaria
from services.ordens import EXECUTADA, META_QUEBRA, listar_ordens, somar_por, totais
from services.quebra import motivos
from services.sincronizacao import sincronizar_base_master
from services.whatsapp import gerar_imagem, legenda_whatsapp, montar_resumo, texto_whatsapp

LIMITE_BARRAS = 8


def _em_javascript(texto: str) -> str:
    """Texto entre aspas. "<" sai escapado: um motivo da planilha não fecha o <script>."""
    return json.dumps(texto).replace("<", "\\u003c")


def _botao_compartilhar(imagem: bytes, legenda: str, texto: str) -> None:
    """Compartilha a imagem com a legenda; sem esse recurso, abre o WhatsApp com o texto."""
    codificada = base64.b64encode(imagem).decode("ascii")
    st.iframe(
        f"""
        <button id="enviar" style="width:100%;height:42px;border:0;border-radius:10px;
          cursor:pointer;background:#128C4B;color:#fff;font:600 15px system-ui,sans-serif">
          Enviar no WhatsApp</button>
        <script>
        document.getElementById("enviar").onclick = async () => {{
          const legenda = {_em_javascript(legenda)};
          const texto = {_em_javascript(texto)};
          try {{
            const bytes = Uint8Array.from(atob("{codificada}"), c => c.charCodeAt(0));
            const arquivo = new File([bytes], "abcdm.png", {{type: "image/png"}});
            if (navigator.canShare && navigator.canShare({{files: [arquivo]}})) {{
              await navigator.share({{files: [arquivo], text: legenda}});
              return;
            }}
          }} catch (erro) {{
            if (erro.name === "AbortError") return;
          }}
          window.open("https://wa.me/?text=" + encodeURIComponent(texto), "_blank");
        }};
        </script>
        """,
        height=60,
    )


@st.dialog("Resumo para o WhatsApp", width="medium")
def _abrir_resumo(base: BaseDiaria) -> None:
    data = base.datas[-1] if base.datas else ""
    periodo = " a ".join(dict.fromkeys([*base.datas[:1], data]))
    resumo = montar_resumo(base.ordens, periodo, base.atualizada_em)
    imagem = gerar_imagem(resumo)
    _botao_compartilhar(imagem, legenda_whatsapp(resumo), texto_whatsapp(resumo))
    st.download_button(
        "Baixar imagem",
        data=imagem,
        file_name=f"abcdm_{data.replace('/', '-') or 'resumo'}.png",
        mime="image/png",
        icon=":material/download:",
        width="stretch",
        on_click="ignore",
    )
    st.caption("No computador, o botão leva o resumo em texto; baixe a imagem para anexar.")
    st.image(imagem)


def _render_acoes(base: BaseDiaria) -> None:
    with st.container(horizontal=True):
        if st.button("Resumo para WhatsApp", icon=":material/share:", type="primary"):
            _abrir_resumo(base)
        if base.atualizada_em:
            st.button(
                "Sincronizar agora",
                icon=":material/sync:",
                on_click=sincronizar_base_master,
                kwargs={"force": True},
            )


def _render_lacunas(base: BaseDiaria) -> None:
    """Avisa só o que falta preencher na planilha, em uma linha."""
    campos = {"Recurso": "sem técnico", "Cidade": "sem cidade", "Início": "sem horário"}
    lacunas = [
        f"{format_integer(quantidade)} {rotulo}"
        for coluna, rotulo in campos.items()
        if (quantidade := int(is_missing(base.ordens[coluna]).sum()))
    ]
    if lacunas:
        st.caption(f":material/edit_note: Falta preencher na planilha: {', '.join(lacunas)}.")


iniciar_pagina("Início", "Situação da operação ABCDM no dia.", ":material/home:")
base = base_ou_parar()
geral = totais(base.ordens)

_render_acoes(base)
render_indicadores(
    [
        Indicador(
            "O.S.", format_integer(geral.total), f"{format_integer(geral.contratos)} contratos"
        ),
        Indicador(
            "Executadas",
            format_integer(geral.executadas),
            f"projeção de {format_integer(geral.projecao)}",
        ),
        Indicador(
            "Pendentes",
            format_integer(geral.pendentes),
            f"{format_percent(geral.pendentes / geral.total)} do total" if geral.total else "",
        ),
        Indicador("Não executadas", format_integer(geral.nao_executadas)),
        Indicador(
            "Quebra",
            format_percent(geral.quebra),
            f"meta {META_QUEBRA:.0%}",
            cor_da_quebra(geral.quebra),
        ),
    ]
)

equipes_col, motivos_col = st.columns(2, gap="large")
with equipes_col:
    st.subheader("O.S. por monitor")
    render_barras(
        somar_por(base.ordens, "Monitor").nlargest(LIMITE_BARRAS, "O.S."),
        "Monitor",
        {"Executadas": AZUL, "Não executadas": LARANJA, "Pendentes": CINZA},
        descricao="O.S. executadas, não executadas e pendentes de cada monitor",
    )
with motivos_col:
    st.subheader("Motivos de quebra")
    render_barras(
        motivos(base.ordens, LIMITE_BARRAS),
        "Motivo",
        {"Não executadas": LARANJA},
        descricao="Tarefas não executadas por motivo",
    )

pendencias = base.ordens.loc[base.ordens["Status Quebra"].ne(EXECUTADA)]
with st.expander(f"Pendentes e não executadas ({format_integer(len(pendencias))})"):
    render_tabela(
        listar_ordens(pendencias),
        descricao="O.S. pendentes e não executadas",
        arquivo="pendencias",
        altura=420,
    )
_render_lacunas(base)

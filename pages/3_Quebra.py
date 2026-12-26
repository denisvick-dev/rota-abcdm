"""Quebra Geral: onde a quebra acontece, por quê e como o dia deve fechar."""

from __future__ import annotations

import streamlit as st

from components.componentes import (
    LARANJA,
    Indicador,
    compartilhar_whatsapp,
    cor_da_quebra,
    render_barras,
    render_indicadores,
    render_tabela,
)
from components.layout import base_ou_parar, iniciar_pagina, segurar_atualizacao
from services.atividades import format_integer, format_percent
from services.base_diaria import BaseDiaria
from services.ordens import (
    DIMENSOES,
    META_QUEBRA,
    META_QUEBRA_MIGRACAO,
    SEGMENTOS,
    meta_do_segmento,
    totais,
)
from services.quebra import (
    CENARIOS,
    auditoria,
    base_classificada,
    conferir_status,
    fila_backoffice,
    matriz_executiva,
    meta_por_linha,
    motivos,
    projetar_fechamento,
    ranking,
    resumo_segmentos,
)
from services.whatsapp import (
    gerar_imagem_quebra,
    legenda_quebra,
    montar_resumo_quebra,
    texto_quebra,
)

LIMITE_BARRAS = 12
NOTA_SEGMENTOS = "Novos Domicílios inclui as PME, por isso os segmentos somam mais que o total."


@st.dialog("Resumo da quebra para o WhatsApp", width="medium", on_dismiss="rerun")
def _abrir_resumo_quebra(base: BaseDiaria) -> None:
    data = base.datas[-1] if base.datas else ""
    periodo = " a ".join(dict.fromkeys([*base.datas[:1], data]))
    resumo = montar_resumo_quebra(base.ordens, periodo, base.atualizada_em)
    imagem = gerar_imagem_quebra(resumo)
    compartilhar_whatsapp(imagem, legenda_quebra(resumo), texto_quebra(resumo))
    st.download_button(
        "Baixar imagem",
        data=imagem,
        file_name=f"abcdm_quebra_{data.replace('/', '-') or 'resumo'}.png",
        mime="image/png",
        icon=":material/download:",
        width="stretch",
        on_click="ignore",
    )
    st.caption("No computador, o botão leva o resumo em texto; baixe a imagem para anexar.")
    st.image(imagem)


def _render_resumo(ordens) -> None:
    metas = {segmento: meta_do_segmento(segmento) for segmento in SEGMENTOS}
    render_tabela(
        matriz_executiva(ordens),
        descricao="Quebra por monitor e segmento",
        arquivo="quebra_matriz",
        metas={**metas, "Quebra geral": META_QUEBRA},
    )
    st.subheader("Por segmento")
    segmentos = resumo_segmentos(ordens)
    render_tabela(
        segmentos,
        descricao="Tarefas e quebra de cada segmento",
        metas={"Quebra": segmentos["Meta"]},
    )
    st.caption(NOTA_SEGMENTOS)
    with st.popover("Como a quebra é calculada", icon=":material/info:", type="tertiary"):
        st.markdown(
            f"""
**Quebra** = improdutivas ÷ (total − pendentes), em O.S. (coluna `Total`).
Acima da meta aparece em vermelho: {META_QUEBRA:.0%}, ou {META_QUEBRA_MIGRACAO:.0%} em Migração.

**Segmentos**
- Novos Domicílios: todos, inclusive as PME
- PME: Novos Domicílios com PME = Sim
- Migração: Mudança de Pacote com GPON = Sim
- Outros: todo o resto

No Backoffice e na base classificada cada O.S. aparece uma vez, e as PME saem como PME.
"""
        )


def _render_causas(ordens) -> None:
    st.subheader("Motivos")
    render_barras(
        motivos(ordens, LIMITE_BARRAS),
        "Motivo",
        {"Não executadas": LARANJA},
        descricao="Tarefas não executadas por motivo",
    )
    st.subheader("Concentração")
    dimensao = st.segmented_control(
        "Ver por",
        list(DIMENSOES),
        default="Técnico",
        required=True,
        label_visibility="collapsed",
        key="quebra_dimensao",
    )
    tabela = ranking(ordens, dimensao)
    render_tabela(
        tabela,
        descricao=f"Quebra por {dimensao.lower()}",
        arquivo=f"quebra_por_{dimensao.lower()}",
        metas={"Quebra": meta_por_linha(tabela)},
        altura=420 if dimensao == "Técnico" else None,
    )
    if dimensao == "Segmento":
        st.caption(NOTA_SEGMENTOS)


def _render_projecao(ordens) -> None:
    dimensao_col, minimo_col, *cenarios_cols = st.columns([1.4, 1, 1.2, 1.2, 1.2], gap="medium")
    dimensao = dimensao_col.selectbox("Agrupar por", list(DIMENSOES), key="projecao_dimensao")
    minimo = minimo_col.number_input("Mínimo de O.S.", min_value=1, value=5, key="projecao_minimo")
    cenarios = {
        nome: coluna.slider(
            nome,
            0,
            100,
            round(chance * 100),
            step=5,
            format="%d%%",
            key=f"projecao_{nome}",
            help="Parte dos pendentes que vira quebra neste cenário.",
        )
        / 100
        for coluna, (nome, chance) in zip(cenarios_cols, CENARIOS.items())
    }
    tabela = projetar_fechamento(ordens, dimensao, cenarios, int(minimo))
    limite = meta_por_linha(tabela)
    render_tabela(
        tabela,
        descricao=f"Quebra esperada no fechamento por {dimensao.lower()}",
        arquivo="quebra_projecao",
        metas={
            coluna: limite
            for coluna in tabela.columns
            if coluna.startswith(("Quebra", "Fechamento"))
        },
    )
    if dimensao == "Segmento":
        st.caption(NOTA_SEGMENTOS)
    st.caption(
        "Fechamento: quebra esperada no fim do dia. "
        "Execução necessária: parte dos pendentes a executar para bater a meta."
    )


def _render_backoffice(ordens) -> None:
    st.caption("Pontos: 2 por não executada e 1 por pendente. Crítica ≥ 20, alta ≥ 10, média ≥ 5.")
    render_tabela(
        fila_backoffice(ordens),
        descricao="Fila de tratamento por técnico e segmento",
        arquivo="quebra_backoffice",
        altura=560,
    )


def _render_auditoria(base) -> None:
    render_tabela(auditoria(base), descricao="Do arquivo às O.S. analisadas")
    conferencia = conferir_status(base.ordens)
    if not conferencia.empty:
        st.subheader("Status da planilha × resultado do painel")
        render_tabela(conferencia, descricao="Conferência do status da O.S.")
    st.subheader("Base classificada")
    render_tabela(
        base_classificada(base.ordens),
        descricao="Uma linha por O.S. com o resultado aplicado",
        arquivo="quebra_base_classificada",
        altura=420,
    )


iniciar_pagina(
    "Quebra Geral", "Onde a quebra acontece e como o dia deve fechar.", ":material/report_problem:"
)
base = base_ou_parar()
geral = totais(base.ordens)

if st.button("Resumo para WhatsApp", icon=":material/share:", type="primary"):
    segurar_atualizacao()
    _abrir_resumo_quebra(base)
render_indicadores(
    [
        Indicador(
            "Quebra",
            format_percent(geral.quebra),
            f"meta {META_QUEBRA:.0%}",
            cor_da_quebra(geral.quebra),
        ),
        Indicador("Não executadas", format_integer(geral.nao_executadas)),
        Indicador("Avaliadas", format_integer(geral.avaliadas), "executadas + não executadas"),
        Indicador("Pendentes", format_integer(geral.pendentes), "fora do cálculo"),
    ]
)

abas = st.tabs(["Resumo", "Causas", "Projeção", "Backoffice", "Auditoria"])
with abas[0]:
    _render_resumo(base.ordens)
with abas[1]:
    _render_causas(base.ordens)
with abas[2]:
    _render_projecao(base.ordens)
with abas[3]:
    _render_backoffice(base.ordens)
with abas[4]:
    _render_auditoria(base)

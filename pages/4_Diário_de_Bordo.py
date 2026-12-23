"""Diário de Bordo: status diário da equipe, gravado na planilha do Google."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from components.componentes import Indicador, render_indicadores, render_tabela
from components.layout import iniciar_pagina
from services import diario_bordo as diario
from services.atividades import format_percent
from services.horario import hoje

VAZIO = "Em branco"


def _limpar_selecao() -> None:
    """Troca a chave da grade; sem isso, a janela de edição reabre sozinha."""
    st.session_state["grade_numero"] = st.session_state.get("grade_numero", 0) + 1


def _gravar(aba: str, equipe: pd.DataFrame, dia: str, status: str) -> None:
    try:
        quantidade = diario.gravar_status(aba, equipe, dia, status)
    except Exception as erro:  # a mensagem do Google ajuda a operação
        st.error(f"Não foi possível salvar: {erro}")
        return
    st.session_state["aviso"] = f"{status or VAZIO} em {dia}: {quantidade} técnico(s)."
    _limpar_selecao()
    st.rerun()


@st.dialog("Alterar status", on_dismiss=_limpar_selecao)
def _editar(aba: str, linha: pd.DataFrame, dia: str) -> None:
    tecnico = linha.iloc[0]
    st.markdown(f"**{tecnico['Técnico']}** · RE {tecnico['RE']}  \n{tecnico['Monitor']} · {dia}")
    opcoes = ["", *diario.STATUS]
    atual = tecnico[dia]
    if atual not in opcoes:
        opcoes.append(atual)
    status = st.selectbox(
        "Status",
        opcoes,
        index=opcoes.index(atual),
        format_func=lambda opcao: opcao or VAZIO,
    )
    if st.button("Salvar", icon=":material/save:", type="primary", width="stretch"):
        _gravar(aba, linha, dia, status)


def _barra_lateral() -> tuple[str, pd.DataFrame, pd.DataFrame]:
    """Período e filtros; devolve a aba, a equipe toda e o recorte escolhido."""
    with st.sidebar:
        st.markdown('<p class="secao-lateral">Período e equipe</p>', unsafe_allow_html=True)
        periodos = list(diario.PERIODOS)
        aba = st.selectbox("Mês", periodos, index=periodos.index(diario.periodo_atual(hoje())))
        try:
            tabela = diario.carregar_ou_criar(aba)
        except Exception as erro:  # credencial, rede ou planilha fora do padrão
            st.error(f"Não foi possível abrir a aba {aba}: {erro}")
            st.stop()
        monitores = st.multiselect(
            "Monitor", sorted(set(tabela["Monitor"]) - {""}), placeholder="Todos"
        )
        busca = st.text_input("Técnico ou RE")
        st.button(
            "Recarregar da planilha",
            icon=":material/refresh:",
            on_click=diario.ler_aba.clear,
            width="stretch",
        )
        with st.expander("Manutenção"):
            if st.button("Criar abas até dez/2027", width="stretch"):
                try:
                    novas = diario.criar_abas_que_faltam()
                    st.caption(f"{len(novas)} aba(s) criada(s).")
                except Exception as erro:
                    st.error(f"Não foi possível criar as abas: {erro}")
    return aba, tabela, diario.filtrar_equipe(tabela, monitores, busca)


def _render_dia(equipe: pd.DataFrame, dia: str) -> None:
    contagem = equipe[dia].value_counts()
    lancados = int(equipe[dia].ne("").sum())
    total = len(equipe)
    principais = {"ATIVO": "Ativos", "FALTA": "Faltas", "ATESTADO": "Atestados"}
    indicadores = [
        Indicador(rotulo, str(int(contagem.get(status, 0))))
        for status, rotulo in principais.items()
    ]
    outros = lancados - sum(int(contagem.get(status, 0)) for status in principais)
    indicadores += [
        Indicador("Outros status", str(outros)),
        Indicador(
            "Sem lançamento",
            str(total - lancados),
            f"{format_percent(lancados / total)} preenchido" if total else "",
        ),
    ]
    render_indicadores(indicadores)


def _estilo(status: str) -> str:
    cor = diario.STATUS.get(status)
    if cor is None:
        return "text-align: center;"
    return f"background-color: {cor.fundo}; color: {cor.texto}; text-align: center;"


def _render_grade(aba: str, equipe: pd.DataFrame, dias: list[str]) -> None:
    siglas = {nome: item.sigla for nome, item in diario.STATUS.items()}
    st.caption(
        "Clique em um dia para alterar. "
        + " · ".join(
            f"{sigla} {nome.capitalize()}" for nome, sigla in siglas.items() if sigla != nome
        )
    )
    evento = st.dataframe(
        equipe.style.map(_estilo, subset=dias).format(
            lambda status: siglas.get(status, status), subset=dias
        ),
        hide_index=True,
        height=560,
        column_config={"Técnico": st.column_config.TextColumn(pinned=True)},
        on_select="rerun",
        selection_mode="single-cell",
        key=f"grade_{aba}_{st.session_state.get('grade_numero', 0)}",
        alt=f"Status diário da equipe em {aba}",
    )
    if evento.selection.cells:
        posicao, coluna = evento.selection.cells[0]
        if coluna in dias and posicao < len(equipe):
            _editar(aba, equipe.iloc[[posicao]], coluna)


def _render_lote(aba: str, equipe: pd.DataFrame, dia: str) -> None:
    st.caption(f"Lança um status em {dia} para os técnicos filtrados.")
    with st.form("lote", border=False):
        status = st.selectbox("Status", list(diario.STATUS))
        sobrescrever = st.checkbox("Trocar também o que já foi lançado")
        enviar = st.form_submit_button("Lançar", icon=":material/done_all:", type="primary")
    if enviar:
        alvo = equipe if sobrescrever else equipe.loc[equipe[dia].eq("")]
        if alvo.empty:
            st.warning("Todos os técnicos filtrados já têm lançamento neste dia.")
        else:
            _gravar(aba, alvo, dia, status)


iniciar_pagina("Diário de Bordo", "Status da equipe em cada dia do mês.", ":material/event_note:")
if aviso := st.session_state.pop("aviso", None):
    st.toast(aviso, icon=":material/check_circle:")

aba, tabela, equipe = _barra_lateral()
dias = diario.colunas_de_dias(tabela)
if not dias or equipe.empty:
    st.info(
        "Nenhum técnico encontrado com os filtros escolhidos." if dias else "A aba não tem dias."
    )
    st.stop()

indice_hoje = hoje().day - 1 if aba == diario.periodo_atual(hoje()) else 0
dia = st.selectbox("Dia", dias, index=min(indice_hoje, len(dias) - 1), width=180)
_render_dia(equipe, dia)

grade_tab, lote_tab, resumo_tab = st.tabs(["Grade do mês", "Lançar em lote", "Resumo por técnico"])
with grade_tab:
    _render_grade(aba, equipe, dias)
with lote_tab:
    _render_lote(aba, equipe, dia)
with resumo_tab:
    render_tabela(
        diario.resumo_por_tecnico(equipe),
        descricao="Dias por status de cada técnico",
        arquivo=f"diario_{aba.lower().replace(' ', '_')}",
    )

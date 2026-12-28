"""Estrutura comum das páginas: abertura, carga da base e linha de contexto."""

from __future__ import annotations

from datetime import datetime
from zipfile import BadZipFile

import pandas as pd
import streamlit as st
from openpyxl.utils.exceptions import InvalidFileException

from components.componentes import injetar_style_css, render_cabecalho
from components.sidebar import arquivo_em_uso, render_filtros, render_menu, render_upload
from services.atividades import entity_set, format_integer
from services.base_diaria import (
    BaseDiaria,
    add_team_metadata,
    filter_activities,
    load_activities,
    load_asset_snapshot,
    prepare_activities,
)
from services.horario import hoje
from services.ordens import FORA_DA_ROTA, classificar_resultado, preparar_ordens
from services.sincronizacao import (
    AUTO_REFRESH_SECONDS,
    CONFIG_FILE,
    COPIA_LOCAL,
    EstadoSincronizacao,
    colunas_minimas_ok,
    estado_sincronizacao,
    sincronizacao_configurada,
    sincronizar_base_master,
)

MENSAGEM_SEM_BASE = "Carregue um arquivo CSV, XLSX ou XLSM pela barra lateral para ver os dados."
# De quanto em quanto tempo a tela procura uma base nova. Só consulta a memória.
INTERVALO_DA_TELA = 15
AJUDA_ATUALIZACAO = (
    f"A planilha é conferida a cada {AUTO_REFRESH_SECONDS // 60} minutos e a tela se atualiza "
    "sozinha quando ela muda, sem perder filtros nem a aba aberta."
)
_VERSAO_VISTA = "versao_vista"
_JANELA_ABERTA = "janela_aberta"


def iniciar_pagina(titulo: str, subtitulo: str, icone: str) -> None:
    """Abertura padrão: configuração, estilo, menu e cabeçalho."""
    st.set_page_config(page_title=f"{titulo} · Painel ABCDM", page_icon=icone, layout="wide")
    st.session_state[_JANELA_ABERTA] = False
    injetar_style_css()
    render_menu()
    render_cabecalho(titulo, subtitulo)


def segurar_atualizacao() -> None:
    """Adia a atualização automática, que fecharia a janela (``st.dialog``) aberta.

    Vale até a página ser redesenhada, o que acontece ao fechar a janela.
    """
    st.session_state[_JANELA_ABERTA] = True


# ── Base compartilhada ─────────────────────────────────────────────────────


@st.cache_data(ttl=600, max_entries=4, show_spinner="Lendo o arquivo…")
def _ler_arquivo(conteudo: bytes, nome: str) -> pd.DataFrame:
    return load_activities(conteudo, nome)


def _abrir_arquivo(conteudo: bytes, nome: str) -> pd.DataFrame:
    try:
        tabela = _ler_arquivo(conteudo, nome)
    except (ValueError, BadZipFile, InvalidFileException) as erro:
        st.error(f"Não foi possível ler o arquivo enviado: {erro}")
        st.stop()
    if not colunas_minimas_ok(tabela):
        st.error(
            "O arquivo não tem as colunas mínimas (status da atividade e contrato). "
            "Encontradas: " + ", ".join(map(str, tabela.columns[:12]))
        )
        st.stop()
    return tabela


def _ler_data(valor: str) -> pd.Timestamp:
    """Data brasileira ou ISO; a ilegível vira a menor data possível."""
    data = pd.to_datetime(valor, format="ISO8601", errors="coerce")
    if pd.isna(data):
        data = pd.to_datetime(valor, dayfirst=True, errors="coerce")
    return pd.Timestamp.min if pd.isna(data) else data


def carregar_base() -> BaseDiaria | None:
    """Arquivo enviado > planilha sincronizada > ``None``.

    Todas as páginas passam por aqui; por isso usam o mesmo arquivo, os mesmos
    filtros e a mesma classificação.
    """
    arquivo = render_upload()
    if arquivo is not None:
        tabela = _abrir_arquivo(arquivo.conteudo, arquivo.nome)
        fonte, versao, atualizada_em = arquivo.nome, None, None
    else:
        planilha = sincronizar_base_master().base
        if planilha is None:
            return None
        tabela, fonte = planilha.dados, planilha.fonte
        versao, atualizada_em = planilha.versao, planilha.horario
        _avisar_mudanca(versao)

    preparada = prepare_activities(tabela)
    atividades = add_team_metadata(preparada.data, load_asset_snapshot())
    datas = sorted(entity_set(atividades, "Data"), key=_ler_data)
    selecao = render_filtros(atividades, datas)
    filtradas = filter_activities(atividades, selecao).reset_index(drop=True)
    return BaseDiaria(
        fonte=fonte,
        versao=versao,
        atualizada_em=atualizada_em,
        datas=selecao.get("Data", datas),
        ordens=preparar_ordens(filtradas),
        linhas=len(filtradas),
        contratos_vazios=preparada.removed_empty_contracts,
        fora_da_rota=int(classificar_resultado(filtradas).eq(FORA_DA_ROTA).sum()),
    )


def _avisar_mudanca(versao: int) -> None:
    """Aviso breve quando a tela já mostrava outra versão da planilha."""
    vista = st.session_state.get(_VERSAO_VISTA, versao)
    st.session_state[_VERSAO_VISTA] = versao
    if vista != versao:
        st.toast("Números atualizados com a planilha nova.", icon=":material/sync:")


def base_ou_parar() -> BaseDiaria:
    """Base com O.S. para mostrar, ou uma mensagem clara e fim da página."""
    aviso = st.empty()
    _avisar_primeira_carga(aviso)
    base = carregar_base()
    aviso.empty()
    if base is None:
        _explicar_sem_base()
        st.stop()
    render_contexto(base)
    if base.ordens.empty:
        st.info("Nenhuma O.S. encontrada com os filtros escolhidos.")
        st.stop()
    return base


def _avisar_primeira_carga(aviso) -> None:
    """Explica a espera do primeiro download, que antes parecia tela vazia."""
    if arquivo_em_uso() is not None or not sincronizacao_configurada():
        return
    if estado_sincronizacao().base is not None:
        return
    aviso.caption(
        ":material/cloud_download: Baixando a planilha master. Na primeira vez "
        "isso leva alguns segundos.",
    )


def _explicar_sem_base() -> None:
    """Diz por que a tela está vazia: arquivo enviado ou planilha master."""
    st.info(MENSAGEM_SEM_BASE, icon=":material/upload_file:")
    if not sincronizacao_configurada():
        st.warning(
            "Este painel não sabe de onde ler a planilha master: nada em "
            f"`{_caminho_do_arquivo_de_config()}` nem em `[planilha_master]` de "
            "`.streamlit/secrets.toml`. Preencha um dos dois e o painel abre com os "
            "dados do dia.",
            icon=":material/link_off:",
        )
        return
    _acompanhar_planilha(versao_exibida=0)


def _caminho_do_arquivo_de_config() -> str:
    """Caminho do arquivo de configuração, relativo à raiz (para a mensagem)."""
    try:
        return str(CONFIG_FILE.relative_to(CONFIG_FILE.parents[2]))
    except (ValueError, IndexError):  # caminho trocado nos testes
        return CONFIG_FILE.name


# ── Linha de contexto e atualização ────────────────────────────────────────


def _quando(horario: datetime) -> str:
    dia = "" if horario.date() == hoje() else f"em {horario:%d/%m} "
    return f"{dia}às {horario:%H:%M}"


def render_contexto(base: BaseDiaria) -> None:
    """Uma linha com arquivo, data, horário da base e o que ficou fora da conta."""
    periodo = " a ".join(dict.fromkeys([*base.datas[:1], *base.datas[-1:]]))
    fora = (
        f"canceladas ou suspensas fora da conta: {format_integer(base.fora_da_rota)}"
        if base.fora_da_rota
        else ""
    )
    if base.versao is None:
        st.caption(_juntar(f"Arquivo: {base.fonte}", periodo, fora))
    else:
        ultima = _ler_data(base.datas[-1]) if base.datas else pd.Timestamp.min
        antiga = pd.Timestamp.min < ultima < pd.Timestamp(hoje())
        _acompanhar_planilha(base.versao, periodo, antiga, fora)


def _juntar(*partes: str) -> str:
    return " · ".join(parte for parte in partes if parte)


@st.fragment(run_every=INTERVALO_DA_TELA)
def _acompanhar_planilha(
    versao_exibida: int, periodo: str = "", antiga: bool = False, fora: str = ""
) -> None:
    """Situação da planilha, sempre em dia; redesenha a página quando ela muda."""
    with st.container(horizontal=True, vertical_alignment="center"):
        situacao = st.container()
        pediu = st.button("Atualizar agora", icon=":material/sync:", type="tertiary")
    with situacao:
        if pediu:
            with st.spinner("Baixando a planilha…"):
                estado = sincronizar_base_master(force=True)
        else:
            estado = sincronizar_base_master()

        mudou = estado.base is not None and estado.base.versao != versao_exibida
        if mudou and not st.session_state.get(_JANELA_ABERTA):
            st.rerun(scope="app")
        if pediu:
            _responder_pedido(estado)
        _render_situacao(estado, periodo, antiga, fora)


def _responder_pedido(estado: EstadoSincronizacao) -> None:
    """Resultado de "Atualizar agora" quando não há números novos."""
    if estado.baixando:
        st.toast("A planilha está demorando. A tela muda assim que ela chegar.")
    elif estado.erro:
        st.toast("A planilha não respondeu. O painel continua tentando.")
    else:
        st.toast("A planilha não mudou desde a última leitura.")


def _render_situacao(estado: EstadoSincronizacao, periodo: str, antiga: bool, fora: str) -> None:
    planilha = estado.base
    if planilha is None:
        if estado.erro:
            st.warning(f"A planilha master não pôde ser baixada. {estado.erro}")
        else:
            st.caption("Baixando a planilha master…")
        return
    if antiga:
        periodo = f":orange[**dados de {periodo}, não de hoje**]"
    salva = f"salva {_quando(planilha.salva_em)}" if planilha.salva_em else ""
    copia = planilha.fonte == COPIA_LOCAL
    conferida = f"{'baixada' if copia else 'conferida'} {_quando(planilha.conferida_em)}"
    st.caption(
        _juntar(f"Arquivo: {planilha.fonte}", periodo, salva, conferida, fora),
        help=_juntar(AJUDA_ATUALIZACAO, planilha.origem and f"Origem: {planilha.origem}"),
    )
    if estado.erro:
        st.markdown(
            ":small[:orange[:material/cloud_off: **Sem resposta da planilha.** Os números são os "
            f"da última leitura, {_quando(planilha.conferida_em)}. O painel continua tentando.]]",
            help=estado.erro,
        )

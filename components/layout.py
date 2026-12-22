"""Shell única das páginas do Painel ABCDM.

Concentra o que antes se repetia em ``streamlit_app.py`` e nos wrappers de
``pages/``: configuração da página, injeção do design system, cabeçalho
corporativo, auto-refresh, upload/sincronização da base e o estado vazio
sem dados. Cada página declara apenas um :class:`Pagina` e chama o seu
renderizador de ``app_pages/``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import pandas as pd
import streamlit as st

from components.componentes import (
    injetar_style_css,
    render_cabecalho_pagina,
    render_titulo_secao,
    render_totale_metric_card,
)
from components.sidebar import (
    render_sidebar_brand,
    render_sidebar_navigation,
    render_upload_sidebar,
)
from services.base_diaria import BaseDiariaPreparada
from services.sincronizacao import obter_contexto_base, verificar_auto_refresh

MENSAGEM_SEM_BASE = (
    "Carregue um arquivo CSV, XLSX ou XLSM pela sidebar (ou aguarde a "
    "sincronização automática da planilha master) para visualizar os dados."
)


@dataclass(frozen=True)
class Pagina:
    """Identidade declarativa de uma página do painel."""

    titulo: str
    icone: str
    subtitulo: str
    titulo_config: str | None = None
    sidebar_recolhida: bool = False

    @property
    def titulo_janela(self) -> str:
        return self.titulo_config or f"{self.titulo} — Painel ABCDM"


def iniciar_pagina(pagina: Pagina, *, auto_refresh: bool = True) -> None:
    """Boot padrão de qualquer página: config, tema, cabeçalho, refresh."""
    st.set_page_config(
        page_title=pagina.titulo_janela,
        page_icon=pagina.icone,
        layout="wide",
        initial_sidebar_state=(
            "collapsed" if pagina.sidebar_recolhida else "auto"
        ),
    )
    injetar_style_css()
    render_sidebar_brand()
    render_sidebar_navigation()
    render_cabecalho_pagina(pagina.titulo, pagina.subtitulo)
    if auto_refresh:
        verificar_auto_refresh()


def contexto_ou_parar() -> BaseDiariaPreparada:
    """Base da sidebar/sync ou estado vazio elegante (interrompe a página)."""
    contexto = obter_contexto_base(render_upload_sidebar())
    if contexto is None:
        st.info(MENSAGEM_SEM_BASE, icon=":material/upload_file:")
        st.stop()
    return contexto


def secao(titulo: str, descricao: str | None = None) -> None:
    """Título de seção corporativo (substitui headers soltos e divisores)."""
    render_titulo_secao(titulo, descricao)


def grade_kpis(cartoes: Sequence[tuple[str, str, str]]) -> None:
    """Faixa de KPI cards TOTALE a partir de (rótulo, valor, acento)."""
    for coluna, (rotulo, valor, acento) in zip(st.columns(len(cartoes)), cartoes):
        with coluna:
            render_totale_metric_card(rotulo, valor, accent=acento)


def datas_da_base(contexto: BaseDiariaPreparada) -> list[str]:
    """Datas distintas da base preparada (coluna ``Data`` preenchida)."""
    return [
        str(valor)
        for valor in contexto.data["Data"].unique()
        if valor and str(valor).strip()
    ]


def aviso_fonte(contexto: BaseDiariaPreparada) -> list[str]:
    """Caption única da fonte: arquivo · datas · contratos removidos.

    Substitui os captions/alertas soltos que cada página montava à mão.
    Devolve as datas distintas (a página decide se exibe a coluna Data).
    """
    datas = datas_da_base(contexto)
    fragmentos = [f"Arquivo: {contexto.source_name}"]
    if datas:
        fragmentos.append(", ".join(datas))
    if contexto.contract_column:
        fragmentos.append(
            f"Contratos vazios removidos: {contexto.contratos_vazios_removidos}"
        )
    st.caption(" · ".join(fragmentos))
    if not contexto.contract_column:
        st.warning(
            "O CSV não contém coluna de contrato; "
            "não foi possível remover contratos vazios."
        )
    if not contexto.baixa_column:
        st.info("Nenhuma coluna de código/baixa foi encontrada no CSV.")
    return datas


def download_csv(
    rotulo: str,
    dados: pd.DataFrame,
    nome_arquivo: str,
    *,
    chave: str | None = None,
) -> None:
    """Botão de download CSV (UTF-8 com BOM) no padrão das páginas."""
    opcoes: dict[str, object] = {}
    if chave:
        opcoes["key"] = chave
    st.download_button(
        rotulo,
        data=dados.to_csv(index=False).encode("utf-8-sig"),
        file_name=nome_arquivo,
        mime="text/csv",
        icon=":material/download:",
        **opcoes,
    )


def cartao_pagina(
    titulo: str,
    descricao: str,
    caminho: str,
    icone: str,
    *,
    rotulo_botao: str = "Acessar",
) -> None:
    """Cartão de navegação da Home (deve ser chamado dentro de uma coluna)."""
    with st.container(border=True):
        st.markdown(f"**{titulo}**")
        st.caption(descricao)
        st.page_link(caminho, label=rotulo_botao, icon=icone)

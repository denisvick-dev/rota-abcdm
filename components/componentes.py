"""Peças visuais do painel: cabeçalho, indicadores, tabelas e gráficos."""

from __future__ import annotations

import base64
import json
from collections.abc import Callable, Sequence
from html import escape
from pathlib import Path
from typing import NamedTuple

import pandas as pd
import streamlit as st

from services.atividades import format_decimal, format_integer, format_percent
from services.ordens import META_QUEBRA, TOTAL_GERAL

STYLE_CSS = Path(__file__).resolve().parent.parent / "style.css"

AZUL = "#012869"
LARANJA = "#F37C04"
VERMELHO = "#B91C1C"
CINZA = "#94A3B8"

_COLUNAS_PERCENTUAIS = ("quebra", "execução", "fechamento", "%", "meta", "acumulado")
LINHAS_SEM_ROLAGEM = 15
Metas = dict[str, float | pd.Series]


class Indicador(NamedTuple):
    """Cartão de número. ``cor`` só é usada quando o valor pede atenção."""

    rotulo: str
    valor: str
    nota: str = ""
    cor: str = "gray"


def injetar_style_css() -> None:
    st.markdown(f"<style>{STYLE_CSS.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


def render_cabecalho(titulo: str, subtitulo: str) -> None:
    st.markdown(
        f'<header class="cabecalho"><h1>{escape(titulo)}</h1><p>{escape(subtitulo)}</p></header>',
        unsafe_allow_html=True,
    )


def render_indicadores(indicadores: Sequence[Indicador]) -> None:
    """Uma linha de cartões neutros; a cor aparece só na nota."""
    for coluna, item in zip(st.columns(len(indicadores)), indicadores):
        coluna.metric(
            item.rotulo,
            item.valor,
            delta=item.nota or None,
            delta_color=item.cor,
            delta_arrow="off",
            border=True,
            height="stretch",
        )


def cor_da_quebra(quebra: float, meta: float = META_QUEBRA) -> str:
    return "red" if quebra > meta else "green"


# ── Tabelas ────────────────────────────────────────────────────────────────


def _formatadores(tabela: pd.DataFrame, metas: Metas) -> dict[str, Callable[[float], str]]:
    """Números em português e com o mesmo arredondamento dos cartões."""
    formatos: dict[str, Callable[[float], str]] = {}
    for coluna in tabela.select_dtypes("number").columns:
        nome = coluna.casefold()
        if coluna in metas or any(marca in nome for marca in _COLUNAS_PERCENTUAIS):
            formatos[coluna] = format_percent
        elif pd.api.types.is_float_dtype(tabela[coluna]):
            formatos[coluna] = format_decimal
        else:
            formatos[coluna] = format_integer
    return formatos


def _pintar(tabela: pd.DataFrame, metas: Metas) -> pd.DataFrame:
    """Vermelho para a quebra acima da meta e negrito no total geral."""
    estilos = pd.DataFrame("", index=tabela.index, columns=tabela.columns)
    for coluna, meta in metas.items():
        estilos.loc[tabela[coluna].gt(meta), coluna] = f"color: {VERMELHO}; font-weight: 600;"
    total = tabela.iloc[:, 0].astype(str).eq(TOTAL_GERAL)
    estilos.loc[total] = estilos.loc[total] + "background-color: #EAF0F7; font-weight: 700;"
    return estilos


def render_tabela(
    tabela: pd.DataFrame,
    *,
    descricao: str,
    arquivo: str | None = None,
    metas: Metas | None = None,
    altura: int | None = None,
) -> None:
    """Tabela padrão do painel, com download opcional em CSV.

    ``metas`` associa coluna de quebra → limite (um número ou um por linha); o
    que passar do limite fica vermelho.
    """
    if tabela.empty:
        st.info("Sem dados para este recorte.")
        return
    tabela = tabela.reset_index(drop=True)
    metas = metas or {}
    st.dataframe(
        tabela.style.apply(_pintar, metas=metas, axis=None).format(_formatadores(tabela, metas)),
        hide_index=True,
        height=altura or ("content" if len(tabela) <= LINHAS_SEM_ROLAGEM else "auto"),
        placeholder="—",
        alt=descricao,
    )
    if arquivo:
        botao_csv(tabela, arquivo)


def botao_csv(tabela: pd.DataFrame, arquivo: str, rotulo: str = "Baixar CSV") -> None:
    """Download em CSV que abre certo no Excel em português."""
    st.download_button(
        rotulo,
        data=tabela.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
        file_name=f"{arquivo}.csv",
        mime="text/csv",
        icon=":material/download:",
        type="tertiary",
        key=f"csv_{arquivo}",
        on_click="ignore",
    )


# ── Gráficos ───────────────────────────────────────────────────────────────


def render_barras(
    tabela: pd.DataFrame, categoria: str, series: dict[str, str], *, descricao: str
) -> None:
    """Barras horizontais (empilhadas quando há mais de uma série: nome → cor)."""
    if tabela.empty:
        st.info("Sem dados para este recorte.")
        return
    empilhado = len(series) > 1
    ultima = list(series)[-1]
    st.echarts_chart(
        {
            "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
            "legend": {"show": empilhado, "top": 0, "left": 0, "itemHeight": 10},
            "grid": {
                "left": 4,
                "right": 40,
                "top": 36 if empilhado else 4,
                "bottom": 4,
                "containLabel": True,
            },
            "xAxis": {"type": "value", "show": False},
            "yAxis": {
                "type": "category",
                "inverse": True,
                "data": tabela[categoria].astype(str).tolist(),
                "axisTick": {"show": False},
                "axisLine": {"show": False},
                "axisLabel": {"width": 210, "overflow": "truncate"},
            },
            "series": [
                {
                    "name": nome,
                    "type": "bar",
                    "stack": "total",
                    "barMaxWidth": 20,
                    "data": tabela[nome].astype(int).tolist(),
                    "itemStyle": {
                        "color": cor,
                        "borderRadius": [0, 4, 4, 0] if nome == ultima else 0,
                    },
                    "label": {"show": not empilhado, "position": "right"},
                }
                for nome, cor in series.items()
            ],
        },
        height=(60 if empilhado else 24) + 32 * len(tabela),
        alt=descricao,
    )


# ── Compartilhar no WhatsApp ─────────────────────────────────────────────────


def _texto_javascript(conteudo: str) -> str:
    """Texto entre aspas. \"<\" sai escapado: um motivo da planilha não fecha o <script>."""
    return json.dumps(conteudo).replace("<", "\\u003c")


def compartilhar_whatsapp(imagem: bytes, legenda: str, texto: str) -> None:
    """Compartilha a imagem com a legenda; sem esse recurso, abre o WhatsApp com o texto."""
    codificada = base64.b64encode(imagem).decode("ascii")
    st.iframe(
        f"""
        <button id="enviar" style="width:100%;height:42px;border:0;border-radius:10px;
          cursor:pointer;background:#128C4B;color:#fff;font:600 15px system-ui,sans-serif">
          Enviar no WhatsApp</button>
        <script>
        document.getElementById("enviar").onclick = async () => {{
          const legenda = {_texto_javascript(legenda)};
          const texto = {_texto_javascript(texto)};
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

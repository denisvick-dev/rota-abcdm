"""Resumo do dia em imagem (PNG) e texto para o WhatsApp."""

from __future__ import annotations

from collections.abc import Sequence
from io import BytesIO
from typing import Any, NamedTuple

import pandas as pd
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.patches import FancyBboxPatch, Rectangle

from services.atividades import format_integer, format_percent
from services.horario import agora
from services.ordens import META_QUEBRA, TOTAL_GERAL, Totais, totais
from services.quebra import motivos, resumo_segmentos
from services.volumetria import tabela_equipes

AZUL = "#012869"
LARANJA = "#F37C04"
TINTA = "#122033"
CINZA = "#64748B"
VERDE = "#047857"
VERMELHO = "#B91C1C"
BORDA = "#E2E8F0"

MAX_EQUIPES = 10
MAX_MOTIVOS = 5


class Resumo(NamedTuple):
    data: str
    totais: Totais
    equipes: pd.DataFrame
    segmentos: pd.DataFrame
    motivos: pd.DataFrame


def montar_resumo(ordens: pd.DataFrame, data: str) -> Resumo:
    """Reúne os números já exibidos no painel; nada é recalculado aqui."""
    equipes = tabela_equipes(ordens)
    segmentos = resumo_segmentos(ordens)
    return Resumo(
        data=data,
        totais=totais(ordens),
        equipes=equipes.loc[equipes["Monitor"].ne(TOTAL_GERAL)].head(MAX_EQUIPES),
        segmentos=segmentos.loc[segmentos["O.S."].gt(0)],
        motivos=motivos(ordens, MAX_MOTIVOS),
    )


def texto_whatsapp(resumo: Resumo) -> str:
    geral = resumo.totais
    linhas = [
        f"📊 *Operação ABCDM* {resumo.data}".rstrip(),
        f"O.S.: {format_integer(geral.total)} · Contratos: {format_integer(geral.contratos)}",
        f"Executadas: {format_integer(geral.executadas)} · "
        f"Não executadas: {format_integer(geral.nao_executadas)} · "
        f"Pendentes: {format_integer(geral.pendentes)}",
        f"Quebra: {format_percent(geral.quebra)} (meta {META_QUEBRA:.0%})",
        f"Projeção: {format_integer(geral.projecao)} executadas",
    ]
    if not resumo.motivos.empty:
        linhas.append("Principais motivos:")
        linhas += [
            f"• {motivo} ({format_integer(quantidade)})"
            for motivo, quantidade in resumo.motivos[["Motivo", "Não executadas"]].head(3).values
        ]
    return "\n".join(linhas)


# ── Imagem ─────────────────────────────────────────────────────────────────

_MARGEM, _LARGURA = 6, 88
_ALTURA_LINHA = 2.7


class _Quadro:
    """Página de 100 unidades de largura, preenchida de cima para baixo."""

    def __init__(self, altura: float) -> None:
        self.figura = Figure(figsize=(10, altura / 10), dpi=200, facecolor="#FFFFFF")
        self.eixo = self.figura.add_axes((0, 0, 1, 1))
        self.eixo.set(xlim=(0, 100), ylim=(0, altura))
        self.eixo.axis("off")
        self.topo = altura
        self.y = altura

    def texto(self, x, y, conteudo, tamanho=9.5, cor=TINTA, negrito=False, alinhar="left"):
        self.eixo.text(
            x,
            y,
            str(conteudo),
            fontsize=tamanho,
            color=cor,
            fontweight="bold" if negrito else "normal",
            ha=alinhar,
            va="center",
            parse_math=False,
        )

    def cabecalho(self, titulo: str, data: str) -> None:
        self.eixo.add_patch(Rectangle((0, self.topo - 11), 100, 11, color=AZUL, lw=0))
        self.eixo.add_patch(Rectangle((0, self.topo - 11.6), 100, 0.6, color=LARANJA, lw=0))
        self.texto(_MARGEM, self.topo - 5.5, titulo, 18, "#FFFFFF", True)
        self.texto(94, self.topo - 5.5, data, 14, "#FFFFFF", True, "right")
        self.y = self.topo - 15

    def cartoes(self, itens: Sequence[tuple[str, str, str, str]]) -> None:
        largura = (_LARGURA - 2 * (len(itens) - 1)) / len(itens)
        for posicao, (rotulo, valor, nota, cor) in enumerate(itens):
            x = _MARGEM + posicao * (largura + 2)
            self.eixo.add_patch(
                FancyBboxPatch(
                    (x, self.y - 11),
                    largura,
                    11,
                    boxstyle="round,pad=0,rounding_size=1",
                    fc="#F8FAFC",
                    ec=BORDA,
                    lw=1,
                )
            )
            self.texto(x + 2, self.y - 2.6, rotulo, 9, CINZA)
            self.texto(x + 2, self.y - 6.1, valor, 18, cor, True)
            self.texto(x + 2, self.y - 9.1, nota, 8, CINZA)
        self.y -= 15.5

    def tabela(
        self,
        titulo: str,
        colunas: Sequence[tuple[str, float]],
        linhas: Sequence[Sequence[Any]],
    ) -> None:
        """Primeira coluna à esquerda; as demais à direita. Célula: texto ou (texto, cor)."""
        self.texto(_MARGEM, self.y, titulo, 12, AZUL, True)
        self.y -= _ALTURA_LINHA
        for indice, (nome, x) in enumerate(colunas):
            self.texto(x, self.y, nome, 8.5, CINZA, alinhar="right" if indice else "left")
        self.y -= 1.5
        for linha in linhas:
            self.eixo.plot([_MARGEM, _MARGEM + _LARGURA], [self.y] * 2, color=BORDA, lw=0.8)
            centro = self.y - _ALTURA_LINHA / 2
            for indice, (celula, (_, x)) in enumerate(zip(linha, colunas)):
                valor, cor = celula if isinstance(celula, tuple) else (celula, TINTA)
                self.texto(
                    x,
                    centro,
                    valor,
                    9.5,
                    cor,
                    negrito=cor != TINTA,
                    alinhar="right" if indice else "left",
                )
            self.y -= _ALTURA_LINHA
        self.y -= 3

    def png(self) -> bytes:
        saida = BytesIO()
        FigureCanvasAgg(self.figura).print_png(saida)
        return saida.getvalue()


def _cortar(texto: str, limite: int) -> str:
    return texto if len(texto) <= limite else texto[: limite - 1].rstrip() + "…"


def _quebra_colorida(quebra: float, meta: float = META_QUEBRA) -> tuple[str, str]:
    if pd.isna(quebra):
        return "—", CINZA
    return format_percent(quebra), VERMELHO if quebra > meta else VERDE


def gerar_imagem(resumo: Resumo) -> bytes:
    """PNG de 2000 px de largura: indicadores, equipes, segmentos e motivos."""
    geral = resumo.totais
    equipes = [
        (
            _cortar(linha["Monitor"], 34),
            format_integer(linha["O.S."]),
            format_integer(linha["Executadas"]),
            format_integer(linha["Pendentes"]),
            _quebra_colorida(linha["Quebra"]),
        )
        for linha in resumo.equipes.to_dict("records")
    ]
    segmentos = [
        (
            linha["Segmento"],
            format_integer(linha["O.S."]),
            format_integer(linha["Não executadas"]),
            f"{linha['Meta']:.0%}",
            _quebra_colorida(linha["Quebra"], linha["Meta"]),
        )
        for linha in resumo.segmentos.to_dict("records")
    ]
    causas = [
        (
            _cortar(linha["Motivo"], 62),
            format_integer(linha["Não executadas"]),
            format_percent(linha["% do total"]),
        )
        for linha in resumo.motivos.to_dict("records")
    ]
    secoes = [secao for secao in (equipes, segmentos, causas) if secao]
    altura = 34 + sum(len(secao) * _ALTURA_LINHA + _ALTURA_LINHA + 4.5 for secao in secoes)

    quadro = _Quadro(altura)
    quadro.cabecalho("Operação ABCDM", resumo.data)
    quebra, cor_quebra = _quebra_colorida(geral.quebra if geral.avaliadas else float("nan"))
    quadro.cartoes(
        [
            ("O.S.", format_integer(geral.total), f"{geral.tecnicos} técnicos", AZUL),
            (
                "Executadas",
                format_integer(geral.executadas),
                f"projeção {format_integer(geral.projecao)}",
                AZUL,
            ),
            ("Pendentes", format_integer(geral.pendentes), "ainda na rota", AZUL),
            (
                "Quebra",
                quebra,
                f"{geral.nao_executadas} não exec. · meta {META_QUEBRA:.0%}",
                cor_quebra,
            ),
        ]
    )
    if equipes:
        quadro.tabela(
            "Por monitor",
            [("Monitor", 6), ("O.S.", 54), ("Executadas", 68), ("Pendentes", 81), ("Quebra", 94)],
            equipes,
        )
    if segmentos:
        quadro.tabela(
            "Quebra por segmento",
            [("Segmento", 6), ("O.S.", 54), ("Não exec.", 68), ("Meta", 81), ("Quebra", 94)],
            segmentos,
        )
    if causas:
        quadro.tabela(
            "Principais motivos", [("Motivo", 6), ("Não exec.", 81), ("Parte", 94)], causas
        )
    quadro.texto(_MARGEM, 2.2, f"Painel ABCDM · {agora():%d/%m/%Y %H:%M}", 8, CINZA)
    return quadro.png()

"""Resumo do dia em imagem (PNG) e texto para o WhatsApp."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any, NamedTuple

import pandas as pd
from matplotlib import font_manager
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.patches import FancyBboxPatch, Rectangle

from services.atividades import format_decimal, format_integer, format_percent
from services.horario import agora
from services.ordens import META_QUEBRA, TOTAL_GERAL, Totais, somar_por, totais
from services.quebra import (
    motivos,
    quebra_sem_cliente_ausente,
    ranking,
    resumo_segmentos,
)
from services.volumetria import por_tecnico, tabela_equipes

AZUL = "#012869"
LARANJA = "#F37C04"
TINTA = "#122033"
CINZA = "#64748B"
CLARO = "#C9D6EC"
VERDE = "#047857"
VERMELHO = "#B91C1C"
BORDA = "#E2E8F0"
FUNDO = "#F1F5FB"

# As mesmas fontes do painel, lidas do repositório: o servidor não as tem.
for _arquivo in (Path(__file__).parents[1] / "assets" / "fonts").glob("*.ttf"):
    font_manager.fontManager.addfont(_arquivo)
# DejaVu Sans vem com o matplotlib e cobre o caractere que faltar nas outras.
TITULO = ["Manrope ExtraBold", "DejaVu Sans"]
NEGRITO = ["Inter SemiBold", "DejaVu Sans"]
NORMAL = ["Inter", "DejaVu Sans"]

MAX_CIDADES = 8
MAX_MOTIVOS = 8
MAX_MOTIVOS_TEXTO = 5
NOTA_PME = "Novos Domicílios inclui as PME."


class Resumo(NamedTuple):
    data: str
    atualizada_em: datetime | None
    totais: Totais
    quebra_sem_ausente: float
    equipes: pd.DataFrame
    segmentos: pd.DataFrame
    cidades: pd.DataFrame
    motivos: pd.DataFrame

    @property
    def quebra(self) -> float:
        """Vazia, e não 0%, quando ainda não há O.S. avaliada."""
        return self.totais.quebra if self.totais.avaliadas else float("nan")

    @property
    def tem_pme(self) -> bool:
        return self.segmentos["Segmento"].eq("PME").any()

    def parte(self, quantidade: int) -> str:
        return format_percent(quantidade / self.totais.total if self.totais.total else 0.0)


def montar_resumo(ordens: pd.DataFrame, data: str, atualizada_em: datetime | None = None) -> Resumo:
    """Reúne os números já exibidos no painel; nada é recalculado aqui."""
    equipes = tabela_equipes(ordens)
    segmentos = resumo_segmentos(ordens)
    return Resumo(
        data=data,
        atualizada_em=atualizada_em,
        totais=totais(ordens),
        quebra_sem_ausente=quebra_sem_cliente_ausente(ordens),
        equipes=equipes.loc[equipes["Monitor"].ne(TOTAL_GERAL)],
        segmentos=segmentos.loc[segmentos["O.S."].gt(0)],
        cidades=somar_por(ordens, "Cidade")
        .sort_values("O.S.", ascending=False, kind="stable")
        .head(MAX_CIDADES),
        motivos=motivos(ordens, MAX_MOTIVOS),
    )


def _nome_do_segmento(linha: dict[str, Any]) -> str:
    """Mostra a meta só no segmento que foge da meta geral."""
    if linha["Meta"] == META_QUEBRA:
        return linha["Segmento"]
    return f"{linha['Segmento']} (meta {linha['Meta']:.0%})"


# ── Texto ──────────────────────────────────────────────────────────────────


def _quebra_em_texto(quebra: float, meta: float = META_QUEBRA) -> str:
    return format_percent(quebra) + (" 🔴" if quebra > meta else "")


def _linha_de_grupo(nome: str, linha: dict[str, Any]) -> str:
    return (
        f"• {nome}: {format_integer(linha['O.S.'])} O.S. · "
        f"{format_integer(linha['Executadas'])} exec. · "
        f"{format_integer(linha['Não executadas'])} não exec. · "
        f"{format_integer(linha['Pendentes'])} pend. · "
        f"quebra {_quebra_em_texto(linha['Quebra'], linha.get('Meta', META_QUEBRA))}"
    )


def legenda_whatsapp(resumo: Resumo) -> str:
    """Só a visão geral, para acompanhar a imagem sem repetir as tabelas."""
    geral = resumo.totais
    linhas = [f"*Operação ABCDM* {resumo.data}".rstrip()]
    if resumo.atualizada_em:
        linhas.append(f"Base atualizada em {resumo.atualizada_em:%d/%m às %H:%M}")
    linhas += [
        "",
        f"O.S.: {format_integer(geral.total)} · Contratos: {format_integer(geral.contratos)}"
        f" · Técnicos: {format_integer(geral.tecnicos)}",
        f"Executadas: {format_integer(geral.executadas)} ({resumo.parte(geral.executadas)})",
        f"Não executadas: {format_integer(geral.nao_executadas)} "
        f"({resumo.parte(geral.nao_executadas)})",
        f"Pendentes: {format_integer(geral.pendentes)} ({resumo.parte(geral.pendentes)})",
        f"*Quebra: {_quebra_em_texto(resumo.quebra)}* (meta {META_QUEBRA:.0%})",
    ]
    if not pd.isna(resumo.quebra_sem_ausente):
        linhas.append(
            f"Quebra sem cliente ausente (106): {format_percent(resumo.quebra_sem_ausente)}"
        )
    linhas.append(f"Projeção: {format_integer(geral.projecao)} executadas no fechamento")
    return "\n".join(linhas)


def texto_whatsapp(resumo: Resumo) -> str:
    """Resumo completo em texto, para quando a imagem não vai junto."""
    secoes = {
        "Por segmento": [
            _linha_de_grupo(_nome_do_segmento(linha), linha)
            for linha in resumo.segmentos.to_dict("records")
        ],
        "Por monitor": [
            _linha_de_grupo(linha["Monitor"], linha) for linha in resumo.equipes.to_dict("records")
        ],
        "Principais cidades": [
            _linha_de_grupo(linha["Cidade"], linha) for linha in resumo.cidades.to_dict("records")
        ],
        "Principais motivos": [
            f"• {linha['Motivo']}: {format_integer(linha['Não executadas'])} "
            f"({format_percent(linha['% do total'])})"
            for linha in resumo.motivos.head(MAX_MOTIVOS_TEXTO).to_dict("records")
        ],
    }
    if resumo.tem_pme:
        secoes["Por segmento"].append(f"_{NOTA_PME}_")
    blocos = [f"*{titulo}*\n" + "\n".join(linhas) for titulo, linhas in secoes.items() if linhas]
    return "\n\n".join([legenda_whatsapp(resumo), *blocos])


# ── Imagem ─────────────────────────────────────────────────────────────────

_MARGEM, _DIREITA = 5, 95
_ALTURA_LINHA = 3.3
_CARTAO = 11.5


class _Tabela(NamedTuple):
    """Primeira coluna à esquerda; as demais à direita. Célula: texto ou (texto, cor)."""

    titulo: str
    colunas: Sequence[tuple[str, float]]
    linhas: Sequence[Sequence[Any]]
    total: Sequence[Any] | None = None
    nota: str = ""

    @property
    def altura(self) -> float:
        linhas = len(self.linhas) + bool(self.total) + bool(self.nota)
        return linhas * _ALTURA_LINHA + 8.7


class _Quadro:
    """Página de 100 unidades de largura (2000 px), preenchida de cima para baixo."""

    def __init__(self, altura: float) -> None:
        self.figura = Figure(figsize=(8, altura * 0.08), dpi=250, facecolor="#FFFFFF")
        self.eixo = self.figura.add_axes((0, 0, 1, 1))
        self.eixo.set(xlim=(0, 100), ylim=(0, altura))
        self.eixo.axis("off")
        self.topo = altura
        self.y = altura

    def texto(self, x, y, conteudo, tamanho=9.5, cor=TINTA, fonte=NORMAL, alinhar="left"):
        self.eixo.text(
            x,
            y,
            str(conteudo),
            fontsize=tamanho,
            color=cor,
            fontfamily=fonte,
            ha=alinhar,
            va="center_baseline",
            parse_math=False,
        )

    def cabecalho(self, resumo: Resumo) -> None:
        self.eixo.add_patch(Rectangle((0, self.topo - 13), 100, 13, color=AZUL, lw=0))
        self.eixo.add_patch(Rectangle((0, self.topo - 13.7), 100, 0.7, color=LARANJA, lw=0))
        titulo, detalhe = self.topo - 5, self.topo - 9.4
        self.texto(_MARGEM, titulo, "Operação ABCDM", 19, "#FFFFFF", TITULO)
        self.texto(_MARGEM, detalhe, "Resumo da rota", 9.5, CLARO)
        self.texto(_DIREITA, titulo, resumo.data, 14, "#FFFFFF", TITULO, "right")
        if resumo.atualizada_em:
            atualizada = f"Base atualizada em {resumo.atualizada_em:%d/%m às %H:%M}"
            self.texto(_DIREITA, detalhe, atualizada, 9.5, CLARO, alinhar="right")
        self.y = self.topo - 17

    def cartoes(self, itens: Sequence[tuple[str, str, str, str]]) -> None:
        largura = (_DIREITA - _MARGEM - 2 * (len(itens) - 1)) / len(itens)
        for posicao, (rotulo, valor, nota, cor) in enumerate(itens):
            x = _MARGEM + posicao * (largura + 2)
            self.eixo.add_patch(
                FancyBboxPatch(
                    (x, self.y - _CARTAO),
                    largura,
                    _CARTAO,
                    boxstyle="round,pad=0,rounding_size=1",
                    fc="#F8FAFC",
                    ec=BORDA,
                    lw=1,
                )
            )
            self.texto(x + 1.8, self.y - 2.6, rotulo, 8.5, CINZA)
            self.texto(x + 1.8, self.y - 6, valor, 17, cor, TITULO)
            self.texto(x + 1.8, self.y - 9.4, nota, 7.5, CINZA)
        self.y -= _CARTAO + 2

    def _linha(self, linha, colunas, fonte=NORMAL) -> None:
        centro = self.y - _ALTURA_LINHA / 2
        for indice, (celula, (_, x)) in enumerate(zip(linha, colunas)):
            valor, cor = celula if isinstance(celula, tuple) else (celula, TINTA)
            self.texto(
                x,
                centro,
                valor,
                9,
                cor,
                NEGRITO if cor != TINTA else fonte,
                "right" if indice else "left",
            )
        self.y -= _ALTURA_LINHA

    def tabela(self, tabela: _Tabela) -> None:
        self.texto(_MARGEM, self.y - 1, tabela.titulo, 12, AZUL, TITULO)
        self.y -= 4
        for indice, (nome, x) in enumerate(tabela.colunas):
            alinhar = "right" if indice else "left"
            self.texto(x, self.y, nome, 8, CINZA, alinhar=alinhar)
        self.y -= 1.7
        for linha in tabela.linhas:
            self.eixo.plot([_MARGEM, _DIREITA], [self.y] * 2, color=BORDA, lw=0.8)
            self._linha(linha, tabela.colunas)
        if tabela.total:
            fundo = (_MARGEM - 1, self.y - _ALTURA_LINHA)
            largura = _DIREITA - _MARGEM + 2
            self.eixo.add_patch(Rectangle(fundo, largura, _ALTURA_LINHA, color=FUNDO, lw=0))
            self._linha(tabela.total, tabela.colunas, NEGRITO)
        if tabela.nota:
            self.texto(_MARGEM, self.y - _ALTURA_LINHA / 2, tabela.nota, 8, CINZA)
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


_COLUNAS = [("O.S.", 55), ("Executadas", 66), ("Não exec.", 76), ("Pendentes", 86), ("Quebra", 95)]


def _numeros(linha: dict[str, Any]) -> list[Any]:
    """Células de :data:`_COLUNAS`, iguais nas tabelas de monitor, segmento e cidade."""
    contagens = ("O.S.", "Executadas", "Não executadas", "Pendentes")
    return [
        *(format_integer(linha[coluna]) for coluna in contagens),
        _quebra_colorida(linha["Quebra"], linha.get("Meta", META_QUEBRA)),
    ]


def _tabelas(resumo: Resumo) -> list[_Tabela]:
    geral = resumo.totais
    total = {
        "O.S.": geral.total,
        "Executadas": geral.executadas,
        "Não executadas": geral.nao_executadas,
        "Pendentes": geral.pendentes,
        "Quebra": resumo.quebra,
    }
    tabelas = [
        _Tabela(
            "Por segmento",
            [("Segmento", _MARGEM), *_COLUNAS],
            [
                (_nome_do_segmento(linha), *_numeros(linha))
                for linha in resumo.segmentos.to_dict("records")
            ],
            nota=NOTA_PME if resumo.tem_pme else "",
        ),
        _Tabela(
            "Por monitor",
            [("Monitor", _MARGEM), ("Técnicos", 46), *_COLUNAS],
            [
                (_cortar(linha["Monitor"], 34), linha["Técnicos"], *_numeros(linha))
                for linha in resumo.equipes.to_dict("records")
            ],
            total=("Total", geral.tecnicos, *_numeros(total)),
        ),
        _Tabela(
            "Principais cidades",
            [("Cidade", _MARGEM), *_COLUNAS],
            [
                (_cortar(linha["Cidade"], 34), *_numeros(linha))
                for linha in resumo.cidades.to_dict("records")
            ],
        ),
        _Tabela(
            "Principais motivos",
            [("Motivo", _MARGEM), ("Não exec.", 84), ("Parte", 95)],
            [
                (
                    _cortar(linha["Motivo"], 62),
                    format_integer(linha["Não executadas"]),
                    format_percent(linha["% do total"]),
                )
                for linha in resumo.motivos.to_dict("records")
            ],
        ),
    ]
    return [tabela for tabela in tabelas if tabela.linhas]


def gerar_imagem(resumo: Resumo) -> bytes:
    """PNG de 2000 px de largura: indicadores, segmentos, equipes, cidades e motivos."""
    geral = resumo.totais
    tabelas = _tabelas(resumo)
    quadro = _Quadro(17 + 2 * (_CARTAO + 2) + 2 + sum(t.altura for t in tabelas) + 4)
    quadro.cabecalho(resumo)
    quadro.cartoes(
        [
            (
                "O.S.",
                format_integer(geral.total),
                f"{format_integer(geral.contratos)} contratos",
                AZUL,
            ),
            (
                "Executadas",
                format_integer(geral.executadas),
                f"{resumo.parte(geral.executadas)} do total",
                AZUL,
            ),
            (
                "Não executadas",
                format_integer(geral.nao_executadas),
                f"{resumo.parte(geral.nao_executadas)} do total",
                AZUL,
            ),
            (
                "Pendentes",
                format_integer(geral.pendentes),
                f"{resumo.parte(geral.pendentes)} do total",
                AZUL,
            ),
        ]
    )
    quebra, cor_quebra = _quebra_colorida(resumo.quebra)
    quadro.cartoes(
        [
            ("Quebra", quebra, f"meta {META_QUEBRA:.0%}", cor_quebra),
            (
                "Quebra sem a baixa 106",
                format_percent(resumo.quebra_sem_ausente),
                "cliente ausente",
                AZUL,
            ),
            ("Projeção", format_integer(geral.projecao), "executadas no fechamento", AZUL),
            (
                "O.S. por técnico",
                format_decimal(por_tecnico(geral.total, geral.tecnicos)),
                f"{format_integer(geral.tecnicos)} técnicos",
                AZUL,
            ),
        ]
    )
    quadro.y -= 2
    for tabela in tabelas:
        quadro.tabela(tabela)
    quadro.texto(_MARGEM, 2.4, "Quebra = não executadas ÷ (O.S. − pendentes)", 7.5, CINZA)
    gerado = f"Painel ABCDM · gerado em {agora():%d/%m/%Y às %H:%M}"
    quadro.texto(_DIREITA, 2.4, gerado, 7.5, CINZA, alinhar="right")
    return quadro.png()


# ── Resumo da quebra ────────────────────────────────────────────────────────
# Focado em onde e por que a quebra acontece: segmento, motivo e concentração.
# Mesma base de ``services.ordens`` do resumo geral; só muda o recorte.


class ResumoQuebra(NamedTuple):
    data: str
    atualizada_em: datetime | None
    totais: Totais
    quebra_sem_ausente: float
    segmentos: pd.DataFrame
    motivos: pd.DataFrame
    concentracao: pd.DataFrame

    @property
    def quebra(self) -> float:
        """Vazia, e não 0%, quando ainda não há O.S. avaliada."""
        return self.totais.quebra if self.totais.avaliadas else float("nan")

    @property
    def tem_pme(self) -> bool:
        return self.segmentos["Segmento"].eq("PME").any()

    def parte(self, quantidade: int) -> str:
        return format_percent(quantidade / self.totais.total if self.totais.total else 0.0)


MAX_CONCENTRACAO = 10


def montar_resumo_quebra(
    ordens: pd.DataFrame, data: str, atualizada_em: datetime | None = None
) -> ResumoQuebra:
    """Números da Quebra Geral: onde a quebra se concentra e por quê."""
    segmentos = resumo_segmentos(ordens)
    return ResumoQuebra(
        data=data,
        atualizada_em=atualizada_em,
        totais=totais(ordens),
        quebra_sem_ausente=quebra_sem_cliente_ausente(ordens),
        segmentos=segmentos.loc[segmentos["O.S."].gt(0)],
        motivos=motivos(ordens, MAX_MOTIVOS),
        concentracao=ranking(ordens, "Técnico", MAX_CONCENTRACAO),
    )


def legenda_quebra(resumo: ResumoQuebra) -> str:
    """Só a visão geral da quebra, para acompanhar a imagem sem repetir as tabelas."""
    geral = resumo.totais
    linhas = [f"*Quebra ABCDM* {resumo.data}".rstrip()]
    if resumo.atualizada_em:
        linhas.append(f"Base atualizada em {resumo.atualizada_em:%d/%m às %H:%M}")
    linhas += [
        "",
        f"Não executadas: {format_integer(geral.nao_executadas)} ({resumo.parte(geral.nao_executadas)})",
        f"Avaliadas: {format_integer(geral.avaliadas)} · Pendentes: {format_integer(geral.pendentes)}",
        f"*Quebra: {_quebra_em_texto(resumo.quebra)}* (meta {META_QUEBRA:.0%})",
    ]
    if not pd.isna(resumo.quebra_sem_ausente):
        linhas.append(
            f"Quebra sem cliente ausente (106): {format_percent(resumo.quebra_sem_ausente)}"
        )
    linhas.append(f"Projeção: {format_integer(geral.projecao)} executadas no fechamento")
    return "\n".join(linhas)


def texto_quebra(resumo: ResumoQuebra) -> str:
    """Resumo da quebra em texto, para quando a imagem não vai junto."""
    secoes = {
        "Por segmento": [
            _linha_de_grupo(_nome_do_segmento(linha), linha)
            for linha in resumo.segmentos.to_dict("records")
        ],
        "Principais motivos": [
            f"• {linha['Motivo']}: {format_integer(linha['Não executadas'])} "
            f"({format_percent(linha['% do total'])})"
            for linha in resumo.motivos.head(MAX_MOTIVOS_TEXTO).to_dict("records")
        ],
        "Onde a quebra se concentra": [
            _linha_de_grupo(linha["Técnico"], linha)
            for linha in resumo.concentracao.to_dict("records")
        ],
    }
    if resumo.tem_pme:
        secoes["Por segmento"].append(f"_{NOTA_PME}_")
    blocos = [f"*{titulo}*\n" + "\n".join(linhas) for titulo, linhas in secoes.items() if linhas]
    return "\n\n".join([legenda_quebra(resumo), *blocos])


def _tabelas_quebra(resumo: ResumoQuebra) -> list[_Tabela]:
    tabelas = [
        _Tabela(
            "Por segmento",
            [("Segmento", _MARGEM), *_COLUNAS],
            [
                (_nome_do_segmento(linha), *_numeros(linha))
                for linha in resumo.segmentos.to_dict("records")
            ],
            nota=NOTA_PME if resumo.tem_pme else "",
        ),
        _Tabela(
            "Principais motivos",
            [("Motivo", _MARGEM), ("Não exec.", 84), ("Parte", 95)],
            [
                (
                    _cortar(linha["Motivo"], 62),
                    format_integer(linha["Não executadas"]),
                    format_percent(linha["% do total"]),
                )
                for linha in resumo.motivos.to_dict("records")
            ],
        ),
        _Tabela(
            "Onde a quebra se concentra",
            [("Técnico", _MARGEM), *_COLUNAS],
            [
                (_cortar(linha["Técnico"], 34), *_numeros(linha))
                for linha in resumo.concentracao.to_dict("records")
            ],
        ),
    ]
    return [tabela for tabela in tabelas if tabela.linhas]


def gerar_imagem_quebra(resumo: ResumoQuebra) -> bytes:
    """PNG de 2000 px de largura: indicadores, segmentos, motivos e concentração."""
    geral = resumo.totais
    tabelas = _tabelas_quebra(resumo)
    quadro = _Quadro(17 + 2 * (_CARTAO + 2) + 2 + sum(t.altura for t in tabelas) + 4)
    quadro.cabecalho(resumo)
    quadro.cartoes(
        [
            (
                "Não executadas",
                format_integer(geral.nao_executadas),
                f"{resumo.parte(geral.nao_executadas)} do total",
                AZUL,
            ),
            (
                "Avaliadas",
                format_integer(geral.avaliadas),
                "executadas + não executadas",
                AZUL,
            ),
            ("Pendentes", format_integer(geral.pendentes), "fora do cálculo", AZUL),
            (
                "Projeção",
                format_integer(geral.projecao),
                "executadas no fechamento",
                AZUL,
            ),
        ]
    )
    quebra, cor_quebra = _quebra_colorida(resumo.quebra)
    quadro.cartoes(
        [
            ("Quebra", quebra, f"meta {META_QUEBRA:.0%}", cor_quebra),
            (
                "Quebra sem a baixa 106",
                format_percent(resumo.quebra_sem_ausente),
                "cliente ausente",
                AZUL,
            ),
            (
                "O.S. por técnico",
                format_decimal(por_tecnico(geral.total, geral.tecnicos)),
                f"{format_integer(geral.tecnicos)} técnicos",
                AZUL,
            ),
        ]
    )
    quadro.y -= 2
    for tabela in tabelas:
        quadro.tabela(tabela)
    quadro.texto(_MARGEM, 2.4, "Quebra = não executadas ÷ (O.S. − pendentes)", 7.5, CINZA)
    gerado = f"Painel ABCDM · gerado em {agora():%d/%m/%Y às %H:%M}"
    quadro.texto(_DIREITA, 2.4, gerado, 7.5, CINZA, alinhar="right")
    return quadro.png()

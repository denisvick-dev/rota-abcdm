"""Volume do dia por equipe e técnico, a partir da base de ``services.ordens``."""

from __future__ import annotations

import pandas as pd

from services.ordens import TOTAL_GERAL, Totais, contar_tecnicos, somar_por, totais

META_OS_POR_TECNICO = 7
META_EXECUCAO = 0.80


def por_tecnico(quantidade: int, tecnicos: int) -> float:
    return quantidade / tecnicos if tecnicos else 0.0


def _completar(tabela: pd.DataFrame) -> pd.DataFrame:
    """Taxa de execução e projeção (execução atual aplicada a todas as O.S.)."""
    avaliadas = tabela["Executadas"] + tabela["Não executadas"]
    tabela["Execução"] = tabela["Executadas"] / avaliadas.where(avaliadas.gt(0))
    tabela["Projeção"] = (tabela["O.S."] * tabela["Execução"]).fillna(0).round().astype(int)
    return tabela


def tabela_equipes(ordens: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por monitor, do maior volume para o menor, e o total geral."""
    tabela = _completar(somar_por(ordens, "Monitor"))
    tabela["Técnicos"] = [
        contar_tecnicos(ordens.loc[ordens["_EquipeMonitor"].eq(monitor)])
        for monitor in tabela["Monitor"]
    ]
    tabela = tabela.sort_values(["O.S.", "Monitor"], ascending=[False, True])

    geral = totais(ordens)
    linha_total = {
        "Monitor": TOTAL_GERAL,
        "Técnicos": geral.tecnicos,
        "O.S.": geral.total,
        "Executadas": geral.executadas,
        "Não executadas": geral.nao_executadas,
        "Pendentes": geral.pendentes,
        "Execução": geral.execucao if geral.avaliadas else float("nan"),
        "Quebra": geral.quebra if geral.avaliadas else float("nan"),
        "Projeção": geral.projecao,
    }
    tabela = pd.concat([tabela, pd.DataFrame([linha_total])], ignore_index=True)
    tabela["O.S./técnico"] = tabela["O.S."] / tabela["Técnicos"].where(tabela["Técnicos"].gt(0))
    return tabela[
        [
            "Monitor",
            "Técnicos",
            "O.S.",
            "Executadas",
            "Não executadas",
            "Pendentes",
            "Execução",
            "Quebra",
            "Projeção",
            "O.S./técnico",
        ]
    ]


def tabela_tecnicos(ordens: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por técnico, com o monitor e o alcance da meta diária."""
    tabela = _completar(somar_por(ordens, "Técnico", "Monitor"))
    tabela["% da meta"] = tabela["Executadas"] / META_OS_POR_TECNICO
    return tabela.sort_values(["O.S.", "Técnico"], ascending=[False, True]).reset_index(drop=True)[
        [
            "Técnico",
            "Monitor",
            "O.S.",
            "Executadas",
            "Não executadas",
            "Pendentes",
            "Execução",
            "Quebra",
            "Projeção",
            "% da meta",
        ]
    ]


def comparar_escala(geral: Totais, montados: int) -> pd.DataFrame:
    """Média por técnico com a equipe escalada (da base) e a montada (informada)."""
    linhas = [
        {
            "Equipe": nome,
            "Técnicos": tecnicos,
            "O.S./técnico": por_tecnico(geral.total, tecnicos),
            "Executadas/técnico": por_tecnico(geral.executadas, tecnicos),
            "Projeção/técnico": por_tecnico(geral.projecao, tecnicos),
            "% da meta": por_tecnico(geral.executadas, tecnicos) / META_OS_POR_TECNICO,
        }
        for nome, tecnicos in (("Escalados", geral.tecnicos), ("Montados", montados))
    ]
    return pd.DataFrame(linhas)

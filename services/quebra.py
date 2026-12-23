"""Tabelas da Quebra Geral, todas a partir da base de ``services.ordens``."""

from __future__ import annotations

import pandas as pd

from services.atividades import clean_text, is_present
from services.base_diaria import BaseDiaria
from services.ordens import (
    META_QUEBRA,
    NAO_EXECUTADA,
    PENDENTE,
    SEGMENTOS,
    SEM_MOTIVO,
    TOTAL_GERAL,
    meta_do_segmento,
    somar_por,
    totais,
)

#: Baixa que a planilha tira da quebra no indicador "exp. 106".
CLIENTE_AUSENTE = "106"

#: Chance de uma tarefa pendente virar quebra em cada cenário.
CENARIOS = {"Otimista": 0.15, "Base": 0.30, "Pessimista": 0.50}

COLUNAS_EXPORTACAO = {
    "Número da WO": "Número da WO",
    "_Contrato": "Contrato",
    "Data": "Data",
    "_EquipeTecnico": "Técnico",
    "_EquipeMonitor": "Monitor",
    "Cidade": "Cidade",
    "_EquipeBase": "Base",
    "Tipo de Atividade.1": "Tipo de atividade",
    "_Segmento": "Segmento",
    "Status da Atividade": "Status na planilha",
    "_Baixa": "Baixa",
    "Status Quebra": "Resultado",
    "_Tarefas": "O.S.",
    "Tarefas executadas": "Executadas",
    "Tarefas não executadas": "Não executadas",
    "Tarefas pendentes": "Pendentes",
    "Motivo da quebra": "Motivo da quebra",
}


def matriz_executiva(ordens: pd.DataFrame) -> pd.DataFrame:
    """Quebra por monitor × segmento, da maior para a menor, com total geral."""
    colunas = ["Monitor", *SEGMENTOS, "Quebra geral", "O.S.", "Contratos"]
    if ordens.empty:
        return pd.DataFrame(columns=colunas)

    segmentos = somar_por(ordens, "Monitor", "Segmento").pivot(
        index="Monitor", columns="Segmento", values="Quebra"
    )
    matriz = somar_por(ordens, "Monitor").set_index("Monitor")
    matriz = matriz.join(segmentos.reindex(columns=list(SEGMENTOS)))
    matriz["Contratos"] = ordens.groupby("_EquipeMonitor")["_Contrato"].nunique()
    matriz = matriz.rename(columns={"Quebra": "Quebra geral"})
    matriz = matriz.sort_values("Quebra geral", ascending=False, na_position="last", kind="stable")

    geral = totais(ordens)
    por_segmento = somar_por(ordens, "Segmento").set_index("Segmento")["Quebra"]
    linha_total = {
        "Monitor": TOTAL_GERAL,
        **por_segmento.reindex(list(SEGMENTOS)).to_dict(),
        "Quebra geral": geral.quebra if geral.avaliadas else float("nan"),
        "O.S.": geral.total,
        "Contratos": geral.contratos,
    }
    return pd.concat([matriz.reset_index(), pd.DataFrame([linha_total])], ignore_index=True)[
        colunas
    ]


def meta_por_linha(tabela: pd.DataFrame) -> pd.Series:
    """Meta de cada linha: a do segmento, quando houver, ou a geral."""
    if "Segmento" in tabela.columns:
        return tabela["Segmento"].map(meta_do_segmento)
    return pd.Series(META_QUEBRA, index=tabela.index)


def resumo_segmentos(ordens: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por segmento, com a meta de cada um."""
    tabela = (
        somar_por(ordens, "Segmento").set_index("Segmento").reindex(list(SEGMENTOS)).reset_index()
    )
    contagens = ["O.S.", "Executadas", "Não executadas", "Pendentes"]
    tabela[contagens] = tabela[contagens].fillna(0).astype(int)
    tabela["Quebra"] = tabela["Quebra"].astype(float)
    tabela["Meta"] = meta_por_linha(tabela)
    return tabela


def quebra_sem_cliente_ausente(ordens: pd.DataFrame) -> float:
    """Quebra sem a baixa 106, como na planilha: só as não executadas diminuem."""
    geral = totais(ordens)
    if not geral.avaliadas or "_Baixa" not in ordens:
        return float("nan")
    ausente = clean_text(ordens["_Baixa"]).str.match(rf"{CLIENTE_AUSENTE}\b").fillna(False)
    ausentes = int(ordens.loc[ausente.astype(bool), "Tarefas não executadas"].sum())
    return (geral.nao_executadas - ausentes) / geral.avaliadas


def ranking(ordens: pd.DataFrame, dimensao: str, limite: int | None = None) -> pd.DataFrame:
    """Onde a quebra se concentra: mais tarefas não executadas primeiro."""
    tabela = somar_por(ordens, dimensao).sort_values(
        ["Não executadas", "Quebra"], ascending=False, kind="stable"
    )
    return (tabela.head(limite) if limite else tabela).reset_index(drop=True)


def motivos(ordens: pd.DataFrame, limite: int | None = None) -> pd.DataFrame:
    """Pareto dos motivos, em tarefas não executadas."""
    colunas = ["Motivo", "Não executadas", "% do total", "% acumulado"]
    if ordens.empty or not ordens["Tarefas não executadas"].sum():
        return pd.DataFrame(columns=colunas)
    quebras = ordens.loc[ordens["Tarefas não executadas"].gt(0)]
    tarefas = quebras.groupby("Motivo da quebra")["Tarefas não executadas"].sum()
    tabela = (
        tarefas.sort_values(ascending=False, kind="stable")
        .rename_axis("Motivo")
        .reset_index(name="Não executadas")
    )
    tabela["% do total"] = tabela["Não executadas"] / tabela["Não executadas"].sum()
    tabela["% acumulado"] = tabela["% do total"].cumsum()
    return (tabela.head(limite) if limite else tabela)[colunas]


def projetar_fechamento(
    ordens: pd.DataFrame,
    dimensao: str,
    cenarios: dict[str, float] | None = None,
    minimo: int = 5,
) -> pd.DataFrame:
    """Quebra esperada no fim do dia, por cenário.

    ``cenarios`` diz qual parte dos pendentes vira quebra. "Execução necessária"
    é a parte dos pendentes que precisa ser executada para fechar na meta; fica
    vazia quando nem executando todos a meta é alcançada.
    """
    chances = cenarios or CENARIOS
    colunas = [
        dimensao,
        "O.S.",
        "Pendentes",
        "Quebra",
        *(f"Fechamento {nome.lower()}" for nome in chances),
        "Execução necessária",
        "Situação",
    ]
    tabela = somar_por(ordens, dimensao)
    tabela = tabela.loc[tabela["O.S."].ge(max(minimo, 1))].copy()
    if tabela.empty:
        return pd.DataFrame(columns=colunas)

    for nome, chance in chances.items():
        esperada = tabela["Não executadas"] + tabela["Pendentes"] * chance
        tabela[f"Fechamento {nome.lower()}"] = esperada / tabela["O.S."]
    meta = meta_por_linha(tabela)
    faltam = (tabela["O.S."] * (1 - meta) - tabela["Executadas"]).clip(lower=0)
    pendentes = tabela["Pendentes"].where(tabela["Pendentes"].gt(0))
    necessaria = faltam / pendentes
    tabela["Execução necessária"] = necessaria.where(necessaria.le(1))
    tabela["Situação"] = "Fora de alcance"
    tabela.loc[faltam.le(tabela["Pendentes"]), "Situação"] = "Em aberto"
    base = tabela[f"Fechamento {list(chances)[len(chances) // 2].lower()}"]
    tabela.loc[base.le(meta), "Situação"] = "Dentro da meta"
    return tabela.sort_values(base.name, ascending=False, kind="stable").reset_index(drop=True)[
        colunas
    ]


def fila_backoffice(ordens: pd.DataFrame) -> pd.DataFrame:
    """Fila de tratamento: cada não executada pesa 2 e cada pendente pesa 1.

    Cada O.S. aparece uma vez: a PME fica só na linha PME.
    """
    colunas = [
        "Prioridade",
        "Monitor",
        "Técnico",
        "Segmento",
        "Não executadas",
        "Pendentes",
        "Pontos",
    ]
    fila = somar_por(ordens, "Monitor", "Técnico", "Segmento", segmento_unico=True)
    fila = fila.loc[fila["Não executadas"].add(fila["Pendentes"]).gt(0)].copy()
    if fila.empty:
        return pd.DataFrame(columns=colunas)
    fila["Pontos"] = fila["Não executadas"] * 2 + fila["Pendentes"]
    fila["Prioridade"] = pd.cut(
        fila["Pontos"],
        [0, 4, 9, 19, float("inf")],
        labels=["Baixa", "Média", "Alta", "Crítica"],
    ).astype(str)
    return fila.sort_values("Pontos", ascending=False, kind="stable").reset_index(drop=True)[
        colunas
    ]


def base_classificada(ordens: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por O.S. com a classificação aplicada, para conferir e exportar."""
    colunas = {origem: nome for origem, nome in COLUNAS_EXPORTACAO.items() if origem in ordens}
    tabela = ordens[list(colunas)].rename(columns=colunas)
    sem_quebra = tabela["Não executadas"].eq(0)
    tabela.loc[sem_quebra, "Motivo da quebra"] = ""
    return tabela.reset_index(drop=True)


def auditoria(base: BaseDiaria) -> pd.DataFrame:
    """Como as linhas do arquivo viraram as O.S. analisadas."""
    ordens = base.ordens
    geral = totais(ordens)
    sem_motivo = ordens["Status Quebra"].eq(NAO_EXECUTADA) & ordens["Motivo da quebra"].eq(
        SEM_MOTIVO
    )
    etapas = [
        ("Linhas sem contrato, descartadas do arquivo", base.contratos_vazios),
        ("Linhas no recorte", base.linhas),
        ("Canceladas, suspensas ou retorno, fora da conta", base.fora_da_rota),
        ("Linhas repetidas da mesma WO ou sem WO", base.linhas - base.fora_da_rota - len(ordens)),
        ("WOs analisadas", len(ordens)),
        ("Contratos", geral.contratos),
        ("O.S. (soma do Total de cada WO)", geral.total),
        ("O.S. executadas", geral.executadas),
        ("O.S. não executadas", geral.nao_executadas),
        ("O.S. pendentes", geral.pendentes),
        ("WOs não executadas sem motivo informado", int(sem_motivo.sum())),
    ]
    return pd.DataFrame(etapas, columns=["Etapa", "Quantidade"])


def conferir_status(ordens: pd.DataFrame) -> pd.DataFrame:
    """Status da O.S. na planilha × resultado do painel, quando a coluna existe."""
    colunas = ["Status da O.S.", "Resultado", "WOs", "O.S."]
    coluna = next((nome for nome in ("Status da O.S 1", "Status da O.S.") if nome in ordens), None)
    if coluna is None:
        return pd.DataFrame(columns=colunas)
    status = clean_text(ordens[coluna])
    comparadas = is_present(status) & ordens["Status Quebra"].ne(PENDENTE)
    tabela = pd.DataFrame(
        {
            "Status da O.S.": status,
            "Resultado": ordens["Status Quebra"],
            "O.S.": ordens["_Tarefas"],
        }
    ).loc[comparadas]
    return (
        tabela.groupby(["Status da O.S.", "Resultado"])["O.S."]
        .agg(["size", "sum"])
        .reset_index()
        .set_axis(colunas, axis=1)
        .sort_values("O.S.", ascending=False, kind="stable")
    )

"""Regra única de O.S. usada por todas as telas.

Cada linha da planilha recebe **um** resultado e cada O.S. (Número da WO) conta
**uma** vez. Main, Volumetria, Quebra Geral e a imagem do WhatsApp partem de
:func:`preparar_ordens` e :func:`totais`, por isso mostram os mesmos números.

Classificação, na ordem em que as regras são testadas:

1. status com cancelado/retorno/suspenso ou Tipo de OS equivalente: fora da rota;
2. baixa "Não Executada" ou status/tipo improdutivo: Não Executada;
3. baixa "Executada" ou ``Concluiu Atividade`` = Sim: Executada;
4. status "não concluído": Não Executada;
5. status concluído/executado ou tipo produtivo: Executada;
6. o restante (pendente, em rota, iniciado): Pendente.

Peso: a O.S. vale ``Total`` tarefas (``Total de tarefas`` nas bases canônicas).
Dentro dela, ``Improdutivo`` são as não executadas; numa O.S. não executada, o
que sobrar continua pendente. Célula vazia não é zero: sem ``Total`` a O.S. vale
1 e sem ``Improdutivo`` vale o resultado da linha inteira.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from services.atividades import (
    clean_text,
    concluiu_atividade,
    entity_set,
    find_column,
    is_present,
    marcacao_verdadeira,
    normalize_header,
    normalize_time,
)

EXECUTADA = "Executada"
NAO_EXECUTADA = "Não Executada"
PENDENTE = "Pendente"
FORA_DA_ROTA = "Fora da rota"

META_QUEBRA = 0.20
META_QUEBRA_MIGRACAO = 0.25

SEGMENTOS = ("Novos Domicílios", "PME", "Migração", "Outros")
DIMENSOES = {
    "Monitor": "_EquipeMonitor",
    "Técnico": "_EquipeTecnico",
    "Cidade": "Cidade",
    "Base": "_EquipeBase",
    "Segmento": "_Segmento",
}
SEM_MOTIVO = "Sem código / motivo informado"
MOTIVO_PARCIAL = "Quebra parcial em O.S. executada"
_MARCADORES = ("0", "1", "0.0", "1.0")
_SEM_TECNICO = ("Sem cadastro", "Sem técnico")


@dataclass(frozen=True)
class Totais:
    """Números de um recorte; as taxas derivam sempre das mesmas parcelas."""

    contratos: int = 0
    tecnicos: int = 0
    total: int = 0
    executadas: int = 0
    nao_executadas: int = 0
    pendentes: int = 0

    @property
    def avaliadas(self) -> int:
        """Total − Pendente."""
        return self.executadas + self.nao_executadas

    @property
    def quebra(self) -> float:
        return taxa_quebra(self.nao_executadas, self.executadas)

    @property
    def execucao(self) -> float:
        return self.executadas / self.avaliadas if self.avaliadas else 0.0

    @property
    def projecao(self) -> int:
        """Executadas no fechamento se os pendentes repetirem a taxa atual."""
        return round(self.total * self.execucao)


def taxa_quebra(nao_executadas, executadas, padrao: float = 0.0):
    """Improdutivo ÷ (Total − Pendente), para números ou colunas inteiras.

    ``Total − Pendente`` é igual a executadas + não executadas. Sem tarefas
    avaliadas, devolve ``padrao``.
    """
    avaliadas = executadas + nao_executadas
    if isinstance(avaliadas, pd.Series):
        return (nao_executadas / avaliadas.where(avaliadas.gt(0))).fillna(padrao).astype(float)
    return nao_executadas / avaliadas if avaliadas else padrao


def meta_do_segmento(segmento: str) -> float:
    return META_QUEBRA_MIGRACAO if segmento == "Migração" else META_QUEBRA


def coluna_de_contrato(activities: pd.DataFrame) -> str:
    """``Contrato``, ``Contrato*`` ou, na falta dos dois, a WO.

    Na aba Base ``Contrato*`` é um marcador (1 em cada linha) que as tabelas
    dinâmicas somam; o número do contrato está em ``Contrato``.
    """
    for coluna in ("Contrato", "Contrato*"):
        if coluna in activities.columns:
            valores = clean_text(activities[coluna])
            if (is_present(valores) & ~valores.isin(_MARCADORES)).any():
                return coluna
    return "Contrato" if "Contrato" in activities.columns else "Número da WO"


# ── Colunas derivadas ──────────────────────────────────────────────────────


def _texto(data: pd.DataFrame, coluna: str | None, padrao: str = "") -> pd.Series:
    """Coluna limpa; ausente ou vazia vira ``padrao``."""
    if coluna is None or coluna not in data.columns:
        return pd.Series(padrao, index=data.index, dtype="string")
    valores = clean_text(data[coluna])
    return valores.where(is_present(valores), padrao)


def _numero(data: pd.DataFrame, coluna: str | None) -> pd.Series:
    """Coluna numérica não negativa; célula vazia ou inválida vira NaN."""
    texto = _texto(data, coluna).str.replace(",", ".", regex=False)
    return pd.to_numeric(texto, errors="coerce").astype(float).clip(lower=0).round()


def _marcada(data: pd.DataFrame, coluna: str) -> pd.Series:
    return marcacao_verdadeira(_texto(data, coluna))


def classificar_resultado(data: pd.DataFrame) -> pd.Series:
    """Resultado de cada linha (ver a ordem das regras no topo do módulo)."""
    status = _texto(data, "Status da Atividade").map(normalize_header)
    baixa = _texto(data, "_StatusBaixa").map(normalize_header)
    tipo = _texto(data, find_column(list(data.columns), "Tipo de OS")).map(normalize_header)
    concluiu = concluiu_atividade(_texto(data, "Concluiu Atividade"))

    regras = [
        (
            status.str.contains("cancel|retorn|suspens")
            | tipo.isin({"cancelado", "saiu do toa", "retorno"}),
            FORA_DA_ROTA,
        ),
        (
            baixa.eq("nao executada")
            | tipo.str.contains("improdutiv")
            | status.str.contains("improdutiv|nao execut"),
            NAO_EXECUTADA,
        ),
        (baixa.eq("executada") | concluiu, EXECUTADA),
        (status.str.contains("nao conclu"), NAO_EXECUTADA),
        (status.str.contains("conclu|execut") | tipo.str.contains("produtiv"), EXECUTADA),
    ]
    resultado = np.select(
        [condicao.fillna(False).to_numpy(dtype=bool) for condicao, _ in regras],
        [rotulo for _, rotulo in regras],
        default=PENDENTE,
    )
    return pd.Series(resultado, index=data.index)


def _segmento(data: pd.DataFrame) -> pd.Series:
    """Segmento pelos campos explícitos: Tipo de Atividade, PME e GPON.

    PME é um recorte de Novos Domicílios. A coluna guarda o mais específico, e
    :func:`somar_por` soma as PME também em Novos Domicílios.
    """
    tipo = _texto(data, "Tipo de Atividade.1").map(normalize_header)
    novos = tipo.eq("novos domicilios").to_numpy(dtype=bool)
    mudanca = tipo.eq("mudanca de pacote").to_numpy(dtype=bool)
    pme = _marcada(data, "PME").to_numpy(dtype=bool)
    gpon = _marcada(data, "GPON").to_numpy(dtype=bool)
    segmento = np.select(
        [novos & pme, novos, mudanca & gpon],
        ["PME", "Novos Domicílios", "Migração"],
        default="Outros",
    )
    return pd.Series(segmento, index=data.index)


def classificar_linhas(activities: pd.DataFrame) -> pd.DataFrame:
    """Acrescenta resultado, tarefas, equipe, segmento e motivo a cada linha."""
    data = activities.copy()
    data["Status Quebra"] = classificar_resultado(data)
    executada = data["Status Quebra"].eq(EXECUTADA)
    nao_executada = data["Status Quebra"].eq(NAO_EXECUTADA)

    peso = "Total" if "Total" in data.columns else "Total de tarefas"
    tarefas = _numero(data, peso).fillna(1)
    improdutivo = _numero(data, "Improdutivo")
    improdutivo = improdutivo.fillna(tarefas.where(nao_executada, 0))
    improdutivo = improdutivo.where(improdutivo.le(tarefas), tarefas)

    nao_executadas = improdutivo.where(executada | nao_executada, 0)
    executadas = (tarefas - improdutivo).where(executada, 0)
    data["_Tarefas"] = tarefas.astype(int)
    data["Tarefas executadas"] = executadas.astype(int)
    data["Tarefas não executadas"] = nao_executadas.astype(int)
    data["Tarefas pendentes"] = (tarefas - executadas - nao_executadas).astype(int)

    tecnico = "_EquipeTecnico" if "_EquipeTecnico" in data.columns else "Recurso"
    data["_EquipeTecnico"] = _texto(data, tecnico, "Sem técnico")
    data["_EquipeMonitor"] = _texto(data, "_EquipeMonitor", "Sem monitor")
    data["_Contrato"] = _texto(data, coluna_de_contrato(data))
    data["_Segmento"] = _segmento(data)

    # O motivo de fechamento externo é a justificativa da operação e prevalece
    # sobre o código de baixa. Numa O.S. executada o código fala da parte feita.
    motivo = _texto(data, "Motivo de Fechamento Externo")
    baixa = _texto(data, "_Baixa").replace("Não informado", "")
    motivo = motivo.where(motivo.ne(""), baixa.where(~executada, MOTIVO_PARCIAL))
    data["Motivo da quebra"] = motivo.where(motivo.ne(""), SEM_MOTIVO)
    return data


def uma_linha_por_os(classificadas: pd.DataFrame) -> pd.DataFrame:
    """Tira o que está fora da rota e fica com uma linha por Número da WO.

    Em linhas repetidas a execução prevalece; depois, a quebra com motivo.
    """
    na_rota = classificadas["Status Quebra"].ne(FORA_DA_ROTA)
    ordens = classificadas.loc[na_rota & is_present(classificadas["Número da WO"])]
    prioridade = ordens["Status Quebra"].map({EXECUTADA: 0, NAO_EXECUTADA: 1, PENDENTE: 2})
    ordens = ordens.loc[prioridade.sort_values(kind="stable").index]
    chave = clean_text(ordens["Número da WO"])
    return ordens.loc[~chave.duplicated()].sort_index()


def preparar_ordens(activities: pd.DataFrame | None) -> pd.DataFrame:
    """Base pronta para os indicadores: uma linha classificada por O.S."""
    if activities is None or activities.empty or "Número da WO" not in activities.columns:
        return pd.DataFrame()
    return uma_linha_por_os(classificar_linhas(activities.reset_index(drop=True)))


# ── Consolidação ───────────────────────────────────────────────────────────


def contar_tecnicos(ordens: pd.DataFrame) -> int:
    return len(entity_set(ordens, "_EquipeTecnico").difference(_SEM_TECNICO))


def totais(ordens: pd.DataFrame) -> Totais:
    """Totais do recorte; é daqui que saem os números de todas as telas."""
    if ordens.empty:
        return Totais()
    return Totais(
        contratos=len(entity_set(ordens, "_Contrato")),
        tecnicos=contar_tecnicos(ordens),
        total=int(ordens["_Tarefas"].sum()),
        executadas=int(ordens["Tarefas executadas"].sum()),
        nao_executadas=int(ordens["Tarefas não executadas"].sum()),
        pendentes=int(ordens["Tarefas pendentes"].sum()),
    )


TOTAL_GERAL = "TOTAL GERAL"
MEDIDAS = {
    "O.S.": "_Tarefas",
    "Executadas": "Tarefas executadas",
    "Não executadas": "Tarefas não executadas",
    "Pendentes": "Tarefas pendentes",
}


def somar_por(ordens: pd.DataFrame, *dimensoes: str, segmento_unico: bool = False) -> pd.DataFrame:
    """Tarefas e quebra por uma ou mais dimensões de :data:`DIMENSOES`.

    A quebra fica vazia (NaN) quando ainda não há tarefas avaliadas. Por
    segmento, as PME entram em PME e em Novos Domicílios, então as linhas somam
    mais que o total; ``segmento_unico`` conta cada O.S. só no seu segmento.
    """
    colunas = [*dimensoes, *MEDIDAS, "Quebra"]
    if ordens.empty:
        return pd.DataFrame(columns=colunas)
    base = pd.DataFrame(
        {nome: _texto(ordens, DIMENSOES[nome], "Não informado") for nome in dimensoes}
        | {medida: ordens[coluna] for medida, coluna in MEDIDAS.items()}
    )
    if "Segmento" in dimensoes and not segmento_unico:
        pme = base.loc[base["Segmento"].eq("PME")].assign(Segmento="Novos Domicílios")
        base = pd.concat([base, pme], ignore_index=True)
    tabela = base.groupby(list(dimensoes), sort=True)[list(MEDIDAS)].sum().reset_index()
    tabela["Quebra"] = taxa_quebra(
        tabela["Não executadas"], tabela["Executadas"], padrao=float("nan")
    )
    return tabela[colunas]


COLUNAS_LISTA = {
    "Data": "Data",
    "_EquipeTecnico": "Técnico",
    "_EquipeMonitor": "Monitor",
    "Número da WO": "Número da WO",
    "_Contrato": "Contrato",
    "Status Quebra": "Resultado",
    "Status da Atividade": "Status",
    "_Tarefas": "O.S.",
    "Tipo de Atividade.1": "Tipo de atividade",
    "Cidade": "Cidade",
    "Início": "Início",
    "Fim": "Fim",
    "_Baixa": "Baixa",
    "Motivo de Fechamento Externo": "Motivo de fechamento",
    "Endereço": "Endereço",
}


def listar_ordens(ordens: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por O.S. com as colunas que a operação consulta."""
    colunas = {origem: nome for origem, nome in COLUNAS_LISTA.items() if origem in ordens}
    # Com um dia só, a data já está na linha de contexto da página.
    if "Data" in colunas and len(entity_set(ordens, "Data")) < 2:
        del colunas["Data"]
    lista = ordens[list(colunas)].rename(columns=colunas)
    for coluna in {"Início", "Fim"} & set(lista.columns):
        lista[coluna] = normalize_time(lista[coluna])
    return lista.reset_index(drop=True)

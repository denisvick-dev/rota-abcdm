"""Página **Quebra Geral** do painel ABCDM.

Baseada na página Quebra Geral do Painel TOTALE
(``pages/quebra_geral.py`` do projeto ``painel-totale``), mas adaptada à base
diária de atividades deste painel: em vez de carregar uma segunda base de O.S.
com colunas próprias (``TOTAL DE TAREFAS``, ``Status Contrato``, ``MONITOR``),
aproveita a base já tratada em ``services/base_diaria.py`` (:func:`prepare_activities`,
:func:`prepare_dashboard_orders`) e a lista de ativos ``data/base/ativos.csv``.

Nomenclatura da operação (aba Base do Rota ABCDM):

* **Contratos** = valores distintos de ``Contrato*``;
* **O.S.** = soma da coluna ``Total`` (``Total de tarefas`` nas bases
  canônicas);
* **Quebra** = Σ ``Improdutivo`` ÷ Σ ``Total``.

O cálculo da quebra é por **tarefas** (O.S. da planilha) e a classificação de
cada contrato (executada, não executada ou pendente) segue os códigos de baixa
de ``data/base/baixas.tsv``.

Estrutura herdada da página de referência:

* Resumo executivo — matriz de quebra por monitor × segmento (ND, PME,
  Migração, Outros) com meta de 20% e TOTAL GERAL;
* Análise detalhada — projeções (otimista/base/pessimista), projeção
  personalizada, rankings, causas raiz (Pareto) e fila de backoffice;
* Auditoria — rastreabilidade do tratamento aplicado à base carregada.
"""

from __future__ import annotations

import unicodedata
from typing import Any

import numpy as np
import pandas as pd
import streamlit as st

from components.layout import grade_kpis, secao
from services.atividades import (
    clean_text,
    concluiu_atividade,
    format_integer,
    format_percent,
    is_present,
    marcacao_verdadeira,
)

# Metas de quebra usadas pela página de referência (Painel TOTALE).
SLA_QUEBRA_MAXIMA = 0.20
SLA_MIGRACAO_MAXIMA = 0.25

SEGMENTOS = ("Novos Domicílios", "PME", "Migração", "Outros")
SEGMENTO_CORES = {
    "Novos Domicílios": "#012869",
    "PME": "#0A48AA",
    "Migração": "#F37C04",
    "Quebra Geral": "#334155",
    "Outros": "#64748B",
}
ESTADOS_VALIDOS = ("Executada", "Não Executada", "Pendente")
DIMENSOES = {
    "Monitor": "_QuebraMonitor",
    "Técnico": "Recurso",
    "Cidade": "Cidade",
    "Base": "_EquipeBase",
    "Segmento": "_Segmento",
}
#: Coluna usada como fonte única do segmento (ND, PME, Migração, Outros).
TIPO_OS_OFICIAL = "Tipo O.S 1"
SEGMENTO_COLUNA = "Segmento"
#: Coluna que define o peso de cada contrato no cálculo (unidade = tarefa/O.S.).
PESO_TAREFAS = "Total de tarefas"
#: Nomenclatura exibida na tela: O.S. = Contratos e Tarefas = O.S.
NOMENCLATURA_TELA = (
    "Nomenclatura: Contratos = Contrato* · O.S. = Total · "
    "Quebra = Improdutivo/Total"
)
#: Fórmula da quebra, exibida nas legendas para não deixar dúvida.
FORMULA_QUEBRA = "Quebra = Σ Improdutivo ÷ Σ Total"
LIMITE_LINHAS_GRAFICO = 15
COLUNAS_PCT = (
    "Quebra",
    "Fechamento",
    "% do Total",
    "Acumulado",
    "Conversão",
)


# ── Preparação da base ─────────────────────────────────────────────────────


def normalizar_chave(value: Any) -> str:
    """Minúsculas sem acento, no mesmo padrão de ``main.normalize_header``."""
    text = str(value or "").strip()
    normalized = unicodedata.normalize("NFKD", text.casefold())
    return "".join(char for char in normalized if not unicodedata.combining(char))


def _coluna(columns: list[str], palavras: tuple[str, ...]) -> str | None:
    """Primeira coluna cujo nome normalizado contém uma das palavras."""
    normalized = {column: normalizar_chave(column) for column in columns}
    for palavra in palavras:
        alvo = normalizar_chave(palavra)
        for column, nome in normalized.items():
            if alvo and alvo == nome:
                return column
    for palavra in palavras:
        alvo = normalizar_chave(palavra)
        for column, nome in normalized.items():
            if alvo and alvo in nome:
                return column
    return None


def _coluna_com_valor(data: pd.DataFrame, palavras: tuple[str, ...]) -> str | None:
    """Primeira coluna candidata que realmente tem valores preenchidos."""
    for palavra in palavras:
        coluna = _coluna(list(data.columns), (palavra,))
        if coluna and is_present(clean_text(data[coluna])).any():
            return coluna
    return None


def classificar_segmento(tipo_os: Any, habilidade: Any) -> str:
    """Segmenta o contrato (O.S.) em Novos Domicílios, PME, Migração ou Outros.

    Mesma lógica de ``main.render_projection_page`` para a base ABCDM
    (código do Tipo O.S. + Habilidade de Trabalho).
    """
    tipo = normalizar_chave(tipo_os)
    habilidade_texto = normalizar_chave(habilidade)
    if not tipo:
        return "Outros"
    # Mudança de pacote/endereço/local é migração, mesmo quando o texto cita
    # "instalar assinatura" (por isso esta checagem vem antes de ND).
    if any(
        chave in tipo
        for chave in ("pme", "juridico", "empresa", "corporativo")
    ):
        return "PME"
    if any(
        chave in tipo
        for chave in (
            "mudanca de pacote",
            "mudanca de endereco",
            "mudanca de local",
            "mudanca de ponto",
            "migra",
            "upgrade",
            "swap",
            "troca de tecnologia",
            "retirar ponto",
        )
    ):
        return "Migração"
    if any(chave in tipo for chave in ("pme", "empresa", "juridico", "corporativo")):
        return "PME"
    if any(
        chave in tipo
        for chave in ("adesao", "instalacao", "instal", "novo", "domicil", "reinstal")
    ):
        return "PME" if "pme" in habilidade_texto else "Novos Domicílios"
    return "Outros"


def _peso_tarefas(data: pd.DataFrame) -> pd.Series:
    """Tarefas (O.S. da planilha) do contrato; usa 1 se a coluna não existir/vier vazia.

    Fonte prioritária: ``Total`` (aba Base do Rota ABCDM). Mantém
    ``Total de tarefas`` como fallback nas bases canônicas — O.S. = Σ Total.
    """
    coluna_peso = next(
        (c for c in ("Total", PESO_TAREFAS) if c in data.columns), None
    )
    if coluna_peso:
        peso = pd.to_numeric(
            clean_text(data[coluna_peso]).str.replace(",", ".", regex=False),
            errors="coerce",
        )
    else:
        peso = pd.Series(np.nan, index=data.index, dtype=float)
    return peso.fillna(1).clip(lower=0).round().astype(int)


def preparar_base(activities: pd.DataFrame) -> pd.DataFrame:
    """Classifica cada contrato (O.S.) em Executada / Não Executada / Pendente.

    Cada linha da base diária é um contrato (``Contrato`` = ``Número da WO``) com
    o seu ``Total de tarefas`` (= quantidade de O.S. da planilha).

    ``activities`` já vem de ``main.prepare_activities`` (contratos vazios e
    suspensos removidos, ``_StatusBaixa`` e ``_Baixa`` calculados).
    """
    if activities is None or activities.empty or "Número da WO" not in activities.columns:
        return pd.DataFrame()

    data = activities.copy()
    work_orders = clean_text(data["Número da WO"])
    data = data.loc[is_present(work_orders)].copy()
    if data.empty:
        return pd.DataFrame()

    # Segmento (ordem de prioridade):
    # 1. Os_Migração = Verdadeiro -> Migração;
    # 2. Tipo de Atividade = "Novos Domicílios": PME = Sim -> PME, senão
    #    Novos Domicílios;
    # 3. coluna "Segmento" preenchida;
    # 4. "Tipo O.S 1" classificado pela habilidade ("Tipo de O.S" vem vazio).
    tipo_coluna = _coluna_com_valor(data, (TIPO_OS_OFICIAL,))
    segmento_coluna = SEGMENTO_COLUNA if SEGMENTO_COLUNA in data.columns else None
    habilidade_coluna = _coluna_com_valor(
        data, ("Habilidade de Trabalho", "Habilidade")
    )
    tipo_atividade_coluna = next(
        (
            c
            for c in ("Tipo de Atividade.1", "Tipo de Atividade", "Tipo Atividade")
            if c in data.columns
        ),
        None,
    )
    if "Login do Técnico" in data.columns:
        data["_QuebraLogin"] = clean_text(data["Login do Técnico"])
    elif "Login do Tecnico" in data.columns:
        data["_QuebraLogin"] = clean_text(data["Login do Tecnico"])
    else:
        data["_QuebraLogin"] = pd.Series("", index=data.index, dtype="string")

    valores_segmento = (
        clean_text(data[segmento_coluna])
        if segmento_coluna
        else pd.Series("", index=data.index, dtype="string")
    )
    tem_segmento = is_present(valores_segmento)
    eh_migracao = (
        marcacao_verdadeira(data["Os_Migração"])
        if "Os_Migração" in data.columns
        else pd.Series(False, index=data.index)
    )
    eh_pme_sim = (
        marcacao_verdadeira(data["PME"])
        if "PME" in data.columns
        else pd.Series(False, index=data.index)
    )
    tipo_atividade_chave = (
        clean_text(data[tipo_atividade_coluna]).map(normalizar_chave)
        if tipo_atividade_coluna
        else pd.Series("", index=data.index, dtype="string")
    )

    def _segmento_da_linha(index) -> str:
        if bool(eh_migracao.at[index]):
            return "Migração"
        if tipo_atividade_chave.at[index] == "novos domicilios":
            return "PME" if bool(eh_pme_sim.at[index]) else "Novos Domicílios"
        if tem_segmento.at[index]:
            return classificar_segmento(valores_segmento.at[index], "")
        return classificar_segmento(
            data.at[index, tipo_coluna] if tipo_coluna else "",
            data.at[index, habilidade_coluna] if habilidade_coluna else "",
        )

    data["_Segmento"] = [_segmento_da_linha(index) for index in data.index]

    if "_EquipeMonitor" in data.columns:
        monitor = clean_text(data["_EquipeMonitor"])
        data["_QuebraMonitor"] = monitor.where(is_present(monitor), "Sem monitor")
    else:
        data["_QuebraMonitor"] = pd.Series("Sem monitor", index=data.index, dtype="string")

    status_key = (
        clean_text(data["Status da Atividade"]).map(normalizar_chave)
        if "Status da Atividade" in data.columns
        else pd.Series("", index=data.index, dtype="string")
    )
    baixa_key = (
        clean_text(data["_StatusBaixa"]).map(normalizar_chave)
        if "_StatusBaixa" in data.columns
        else pd.Series("", index=data.index, dtype="string")
    )
    os_type_key = (
        clean_text(data[tipo_coluna]).map(normalizar_chave)
        if tipo_coluna
        else pd.Series("", index=data.index, dtype="string")
    )

    nao_executada = (
        baixa_key.eq("nao executada")
        | os_type_key.str.contains("improdutiv", regex=False)
        | status_key.str.contains("nao execut|improdutiv", regex=True)
    )
    concluiu_flag = (
        concluiu_atividade(data["Concluiu Atividade"])
        if "Concluiu Atividade" in data.columns
        else pd.Series(False, index=data.index)
    )
    executada = (
        concluiu_flag
        | baixa_key.eq("executada")
        | os_type_key.eq("produtiva")
        | status_key.str.contains("conclu|execut", regex=True)
    ) & ~nao_executada
    data["_Tarefas"] = _peso_tarefas(data)
    data["Status Quebra"] = "Pendente"
    data.loc[nao_executada, "Status Quebra"] = "Não Executada"
    data.loc[executada, "Status Quebra"] = "Executada"

    # Um contrato tem uma única classificação: a conclusão prevalece; depois a
    # quebra (com o motivo registrado); por último o que segue pendente.
    data["_Prioridade"] = (
        data["Status Quebra"].map({"Pendente": 0, "Não Executada": 1, "Executada": 2}).fillna(0).astype(int)
    )
    data = data.sort_values("_Prioridade", ascending=False, kind="stable")
    data = data.drop_duplicates("Número da WO", keep="first").drop(columns="_Prioridade")

    # O peso vale por contrato: o Total de tarefas repetido em cada linha da
    # mesma WO é o mesmo número, então basta a linha que sobrou (nunca somar de novo).
    data["Tarefas executadas"] = np.where(
        data["Status Quebra"].eq("Executada"), data["_Tarefas"], 0
    ).astype(int)
    data["Tarefas não executadas"] = np.where(
        data["Status Quebra"].eq("Não Executada"), data["_Tarefas"], 0
    ).astype(int)
    data["Tarefas pendentes"] = np.where(
        data["Status Quebra"].eq("Pendente"), data["_Tarefas"], 0
    ).astype(int)

    # Aba Base (Rota ABCDM): a quebra da linha é a própria coluna Improdutivo
    # (dentro das Total da linha) — executadas = Total - Improdutivo nas
    # linhas executadas; o agregado vira Σ Improdutivo / Σ Total.
    if "Improdutivo" in data.columns:
        improdutivo = pd.to_numeric(
            clean_text(data["Improdutivo"]).str.replace(",", ".", regex=False),
            errors="coerce",
        ).fillna(0).clip(lower=0)
        improdutivo = improdutivo.where(
            improdutivo <= data["_Tarefas"], data["_Tarefas"]
        ).round().astype(int)
        data["Tarefas não executadas"] = improdutivo
        data["Tarefas executadas"] = np.where(
            data["Status Quebra"].eq("Executada"),
            data["_Tarefas"] - improdutivo,
            0,
        ).astype(int)
        data["Tarefas pendentes"] = (
            data["_Tarefas"] - data["Tarefas não executadas"] - data["Tarefas executadas"]
        ).astype(int)

    # Motivo explícito de fechamento externo prevalece sobre o código de
    # baixa quando preenchido (é a justificativa operacional da quebra).
    motivo_coluna = "Motivo de Fechamento Externo"
    motivo_externo = (
        clean_text(data[motivo_coluna])
        if motivo_coluna in data.columns
        else pd.Series("", index=data.index, dtype="string")
    )
    motivo_baixa = (
        clean_text(data["_Baixa"])
        if "_Baixa" in data.columns
        else pd.Series("", index=data.index, dtype="string")
    )
    motivo = motivo_externo.where(is_present(motivo_externo), motivo_baixa)
    data["Motivo da quebra"] = motivo.where(is_present(motivo), "Sem código / motivo informado")
    return data


# ── Indicadores ────────────────────────────────────────────────────────────


def contar(frame: pd.DataFrame, mask: pd.Series | None = None) -> int:
    """Tarefas (O.S. da planilha) do recorte, contadas por contrato único."""
    if frame is None or frame.empty or "_Tarefas" not in frame.columns:
        return 0
    selected = frame if mask is None else frame.loc[mask]
    if selected.empty:
        return 0
    return int(pd.to_numeric(selected["_Tarefas"], errors="coerce").fillna(0).sum())


def _coluna_contratos(frame: pd.DataFrame) -> str:
    """Coluna de identidade do contrato: Contrato* (aba Base) ou Número da WO."""
    if "Contrato*" in frame.columns:
        contrato = clean_text(frame["Contrato*"])
        if is_present(contrato).any():
            return "Contrato*"
    if "Número da WO" in frame.columns:
        wo = clean_text(frame["Número da WO"])
        if is_present(wo).any():
            return "Número da WO"
    return "Contrato*" if "Contrato*" in frame.columns else "Número da WO"


def contar_os(frame: pd.DataFrame, mask: pd.Series | None = None) -> int:
    """Contratos no recorte: distintos em Contrato* (fallback: Número da WO)."""
    if frame is None or frame.empty:
        return 0
    selected = frame if mask is None else frame.loc[mask]
    if selected.empty:
        return 0
    coluna = _coluna_contratos(selected)
    if coluna not in selected.columns:
        return 0
    return int(clean_text(selected[coluna]).nunique())


def taxa_quebra(
    nao_executadas: pd.Series | float,
    executadas: pd.Series | float,
    padrao: float = 0.0,
    total: pd.Series | float | None = None,
) -> float | pd.Series:
    """Quebra = Σ Improdutivo ÷ Σ Total (denominador ``total`` informado).

    Sem ``total``, cai para não executadas ÷ (não executadas + executadas)
    (bases sem a coluna Total). Os valores são tarefas — as O.S. da
    planilha —, não os contratos.
    """
    if not isinstance(nao_executadas, pd.Series):
        nao_executadas = pd.Series([float(nao_executadas)])
    if not isinstance(executadas, pd.Series):
        executadas = pd.Series([float(executadas)], index=nao_executadas.index)
    nao_numerico = pd.to_numeric(nao_executadas, errors="coerce").fillna(0)
    if total is None:
        denominador = (
            pd.to_numeric(executadas, errors="coerce").fillna(0) + nao_numerico
        )
    else:
        if not isinstance(total, pd.Series):
            total = pd.Series([float(total)], index=nao_numerico.index)
        total_numerico = pd.to_numeric(total, errors="coerce").fillna(0)
        denominador = pd.Series(
            np.asarray(total_numerico, dtype=float), index=nao_numerico.index
        )
    resultado = divisao_segura(nao_numerico, denominador, padrao=padrao)
    if len(resultado) == 1:
        return float(resultado.iloc[0])
    return resultado


def divisao_segura(numerador: pd.Series, denominador: pd.Series, padrao: float = 0.0) -> pd.Series:
    """Divisão vetorizada sem ``inf`` (denominador 0 → ``padrao``)."""
    n = pd.to_numeric(numerador, errors="coerce").fillna(0).to_numpy(dtype=float)
    d = pd.to_numeric(denominador, errors="coerce").fillna(0).to_numpy(dtype=float)
    out = np.full_like(n, padrao, dtype=float)
    np.divide(n, d, out=out, where=d > 0)
    return pd.Series(out, index=numerador.index)


def matriz_executiva(df: pd.DataFrame) -> pd.DataFrame:
    """Quebra em tarefas por monitor × segmento, com linha TOTAL GERAL."""
    colunas = ["Monitor", *SEGMENTOS, "Quebra Geral", "Tarefas", "Contratos"]
    if df is None or df.empty:
        return pd.DataFrame(columns=colunas)
    validos = df.loc[df["Status Quebra"].isin([*ESTADOS_VALIDOS])].copy()
    if validos.empty:
        return pd.DataFrame(columns=colunas)
    # Tarefas, não contratos: cada contrato pesa o seu Total de tarefas.
    validos["_Executada"] = validos["Tarefas executadas"]
    validos["_NaoExecutada"] = validos["Tarefas não executadas"]

    pivot = validos.pivot_table(
        index="_QuebraMonitor",
        columns="_Segmento",
        values="_NaoExecutada",
        aggfunc="sum",
        fill_value=0,
    )
    executadas = validos.pivot_table(
        index="_QuebraMonitor",
        columns="_Segmento",
        values="_Executada",
        aggfunc="sum",
        fill_value=0,
    )
    total_pivot = validos.pivot_table(
        index="_QuebraMonitor",
        columns="_Segmento",
        values="_Tarefas",
        aggfunc="sum",
        fill_value=0,
    )
    coluna_contrato = _coluna_contratos(validos)
    total = validos.groupby("_QuebraMonitor").agg(
        executada=("_Executada", "sum"),
        nao_executada=("_NaoExecutada", "sum"),
        tarefas=("_Tarefas", "sum"),
        os=(coluna_contrato, "nunique"),
    )
    matriz = pd.DataFrame(index=total.index)
    for segmento in SEGMENTOS:
        if segmento in pivot.columns:
            nao_exec = pd.to_numeric(pivot[segmento], errors="coerce").fillna(0)
            exec_ = pd.to_numeric(executadas.get(segmento), errors="coerce").fillna(0)
            matriz[segmento] = taxa_quebra(
                nao_exec,
                exec_,
                padrao=np.nan,
                total=(
                    total_pivot[segmento]
                    if segmento in total_pivot.columns
                    else None
                ),
            )
        else:
            matriz[segmento] = np.nan
    matriz["Quebra Geral"] = taxa_quebra(
        total["nao_executada"],
        total["executada"],
        padrao=np.nan,
        total=total["tarefas"],
    )
    matriz["Tarefas"] = total["tarefas"].astype(int)
    matriz["Contratos"] = total["os"].astype(int)
    matriz = matriz.reset_index().rename(columns={"_QuebraMonitor": "Monitor"})
    matriz = matriz.sort_values("Quebra Geral", ascending=False, na_position="last", kind="stable")

    total_row: dict[str, Any] = {
        "Monitor": "TOTAL GERAL",
        "Quebra Geral": taxa_quebra(
            float(validos["_NaoExecutada"].sum()),
            float(validos["_Executada"].sum()),
            padrao=np.nan,
            total=float(validos["_Tarefas"].sum()),
        ),
        "Tarefas": int(validos["_Tarefas"].sum()),
        "Contratos": int(clean_text(validos[coluna_contrato]).nunique()),
    }
    for segmento in SEGMENTOS:
        recorte = validos.loc[validos["_Segmento"].eq(segmento)]
        total_row[segmento] = taxa_quebra(
            float(recorte["_NaoExecutada"].sum()),
            float(recorte["_Executada"].sum()),
            padrao=np.nan,
            total=float(recorte["_Tarefas"].sum()),
        )
    return pd.concat(
        [matriz, pd.DataFrame([total_row], columns=matriz.columns)],
        ignore_index=True,
    )[colunas]


def tabela_cenarios(
    df: pd.DataFrame,
    grupo: str,
    p_otimista: float,
    p_base: float,
    p_pessimista: float,
    minimo_alocacao: int = 5,
) -> pd.DataFrame:
    """Cenários de fechamento: pendentes convertem (ou não) em execução."""
    colunas = [
        grupo,
        "Executada",
        "Não Executada",
        "Pendente",
        "Considerado",
        "Alocado",
        "Quebra Atual",
        "Fechamento Otimista",
        "Fechamento Base",
        "Fechamento Pessimista",
    ]
    if df is None or df.empty or grupo not in df.columns:
        return pd.DataFrame(columns=colunas)
    p_otimista, p_base, p_pessimista = (
        float(np.clip(valor, 0, 1)) for valor in (p_otimista, p_base, p_pessimista)
    )
    base = df.copy()
    exec_flag = base["Tarefas executadas"]
    nao_exec_flag = base["Tarefas não executadas"]
    pend_flag = base["Tarefas pendentes"]
    rotulos = clean_text(base[grupo])
    base[grupo] = rotulos.where(is_present(rotulos), "Não informado")

    agregado = (
        base.assign(_Executada=exec_flag, _NaoExecutada=nao_exec_flag, _Pendente=pend_flag)
        .groupby(grupo)[["_Executada", "_NaoExecutada", "_Pendente"]]
        .sum()
        .reset_index()
        .rename(columns={"_Executada": "Executada", "_NaoExecutada": "Não Executada", "_Pendente": "Pendente"})
    )
    for coluna in ("Executada", "Não Executada", "Pendente"):
        agregado[coluna] = pd.to_numeric(agregado[coluna], errors="coerce").fillna(0).astype(int)
    agregado["Considerado"] = agregado["Executada"] + agregado["Não Executada"]
    agregado["Alocado"] = agregado["Considerado"] + agregado["Pendente"]
    agregado["Quebra Atual"] = taxa_quebra(
        agregado["Não Executada"], agregado["Executada"], total=agregado["Alocado"]
    )
    for nome, probabilidade in (
        ("Otimista", p_otimista),
        ("Base", p_base),
        ("Pessimista", p_pessimista),
    ):
        agregado[f"Fechamento {nome}"] = divisao_segura(
            agregado["Não Executada"] + agregado["Pendente"] * probabilidade,
            agregado["Alocado"],
        )
    return (
        agregado.loc[agregado["Alocado"] >= minimo_alocacao]
        .sort_values("Fechamento Base", ascending=False, kind="stable")
        .reset_index(drop=True)[colunas]
    )


def projetar(
    df: pd.DataFrame,
    probabilidade: float = 0.30,
    grupo: str = "Monitor",
    minimo_alocacao: int = 5,
) -> pd.DataFrame:
    """Projeção personalizada: quanto do pendente precisa converter para bater a meta."""
    colunas = [
        grupo,
        "Executada",
        "Não Executada",
        "Pendente",
        "Alocado",
        "Quebra Atual",
        "Projeção Fechamento",
        "Conversão Necessária",
        "Status Meta",
    ]
    if df is None or df.empty or grupo not in df.columns:
        return pd.DataFrame(columns=colunas)
    probabilidade = float(np.clip(probabilidade, 0, 1))
    base = df.copy()
    rotulos = clean_text(base[grupo])
    base[grupo] = rotulos.where(is_present(rotulos), "Não informado")
    agregado = (
        base.assign(
            _Executada=base["Tarefas executadas"],
            _NaoExecutada=base["Tarefas não executadas"],
            _Pendente=base["Tarefas pendentes"],
        )
        .groupby(grupo)[["_Executada", "_NaoExecutada", "_Pendente"]]
        .sum()
        .reset_index()
        .rename(columns={"_Executada": "Executada", "_NaoExecutada": "Não Executada", "_Pendente": "Pendente"})
    )
    for coluna in ("Executada", "Não Executada", "Pendente"):
        agregado[coluna] = pd.to_numeric(agregado[coluna], errors="coerce").fillna(0).astype(int)
    agregado["Alocado"] = agregado["Executada"] + agregado["Não Executada"] + agregado["Pendente"]
    agregado = agregado.loc[agregado["Alocado"] >= minimo_alocacao].copy()
    agregado["Quebra Atual"] = taxa_quebra(
        agregado["Não Executada"], agregado["Executada"], total=agregado["Alocado"]
    )
    agregado["Projeção Fechamento"] = divisao_segura(
        agregado["Não Executada"] + agregado["Pendente"] * (1 - probabilidade),
        agregado["Alocado"],
    )
    conversao = divisao_segura(
        agregado["Alocado"] * (1 - SLA_QUEBRA_MAXIMA) - agregado["Executada"],
        agregado["Pendente"],
    ).clip(0, 1)
    agregado["Conversão Necessária"] = np.where(agregado["Pendente"].gt(0), conversao, 0.0)
    projecao = agregado["Projeção Fechamento"]
    agregado["Status Meta"] = np.select(
        [
            projecao.le(SLA_QUEBRA_MAXIMA),
            projecao.le(SLA_QUEBRA_MAXIMA * 1.25),
            projecao.le(SLA_QUEBRA_MAXIMA * 1.5),
        ],
        ["Dentro da meta", "Atenção", "Crítico"],
        default="Muito crítico",
    )
    return (
        agregado.sort_values("Projeção Fechamento", ascending=False, kind="stable")
        .reset_index(drop=True)[colunas]
    )


def causa_raiz(df: pd.DataFrame, top_n: int = 10) -> pd.DataFrame:
    """Pareto dos motivos de baixa, em tarefas não executadas."""
    colunas = ["Motivo de Baixa", "Tarefas", "% do Total", "Acumulado"]
    if df is None or df.empty:
        return pd.DataFrame(columns=colunas)
    quebras = df.loc[df["Status Quebra"].eq("Não Executada")].copy()
    if quebras.empty:
        return pd.DataFrame(columns=colunas)
    motivos = clean_text(quebras["Motivo da quebra"])
    quebras["Motivo de Baixa"] = motivos.where(is_present(motivos), "Sem registro")
    total = int(quebras["Tarefas não executadas"].sum())
    resumo = (
        quebras.groupby("Motivo de Baixa")["Tarefas não executadas"]
        .sum()
        .nlargest(top_n)
        .reset_index()
        .rename(columns={"Tarefas não executadas": "Tarefas"})
    )
    resumo["% do Total"] = divisao_segura(resumo["Tarefas"], pd.Series(total, index=resumo.index))
    resumo["Acumulado"] = resumo["% do Total"].cumsum()
    return resumo[colunas]


def fila_backoffice(df: pd.DataFrame) -> pd.DataFrame:
    """Fila priorizada em tarefas: quebra pesa 2 e pendência pesa 1."""
    colunas = [
        "Classificação",
        "Monitor",
        "Técnico",
        "Segmento",
        "Não Executada",
        "Pendente",
        "Total na fila",
        "Prioridade",
    ]
    if df is None or df.empty:
        return pd.DataFrame(columns=colunas)
    fila = df.loc[df["Status Quebra"].isin(["Não Executada", "Pendente"])].copy()
    if fila.empty:
        return pd.DataFrame(columns=colunas)
    rotulos = {
        "Técnico": ("Recurso", "Sem técnico"),
        "Monitor": ("_QuebraMonitor", "Sem monitor"),
        "Segmento": ("_Segmento", "Outros"),
    }
    for destino, (origem, padrao) in rotulos.items():
        valores = clean_text(fila[origem]) if origem in fila.columns else pd.Series("", index=fila.index)
        fila[destino] = valores.where(is_present(valores), padrao)
    agregado = (
        fila.assign(
            _NaoExecutada=fila["Tarefas não executadas"],
            _Pendente=fila["Tarefas pendentes"],
        )
        .groupby(["Monitor", "Técnico", "Segmento"])[["_NaoExecutada", "_Pendente"]]
        .sum()
        .reset_index()
        .rename(columns={"_NaoExecutada": "Não Executada", "_Pendente": "Pendente"})
    )
    agregado["Total na fila"] = agregado["Não Executada"] + agregado["Pendente"]
    agregado["Prioridade"] = agregado["Não Executada"] * 2 + agregado["Pendente"]
    agregado["Classificação"] = np.select(
        [
            agregado["Prioridade"].ge(20),
            agregado["Prioridade"].ge(10),
            agregado["Prioridade"].ge(5),
        ],
        ["Crítico", "Alta", "Média"],
        default="Baixa",
    )
    return (
        agregado.sort_values("Prioridade", ascending=False, kind="stable")
        .reset_index(drop=True)[colunas]
    )


def resumo_segmentos(df: pd.DataFrame) -> pd.DataFrame:
    """Quebra por segmento com meta específica (migração tem SLA próprio)."""
    colunas = ["Segmento", "Tarefas executadas", "Tarefas não executadas", "Tarefas avaliadas", "Quebra", "Meta", "Situação"]
    if df is None or df.empty:
        return pd.DataFrame(columns=colunas)
    linhas = []
    for segmento in SEGMENTOS:
        recorte = df.loc[df["_Segmento"].eq(segmento) & df["Status Quebra"].isin(["Executada", "Não Executada"])]
        executadas = int(recorte.loc[recorte["Status Quebra"].eq("Executada"), "Tarefas executadas"].sum())
        nao_executadas = int(
            recorte.loc[recorte["Status Quebra"].eq("Não Executada"), "Tarefas não executadas"].sum()
        )
        avaliadas = executadas + nao_executadas
        total_segmento = int(df.loc[df["_Segmento"].eq(segmento), "_Tarefas"].sum())
        quebra = float(
            taxa_quebra(nao_executadas, executadas, total=total_segmento)
        )
        meta = SLA_MIGRACAO_MAXIMA if segmento == "Migração" else SLA_QUEBRA_MAXIMA
        linhas.append(
            {
                "Segmento": segmento,
                "Tarefas executadas": executadas,
                "Tarefas não executadas": nao_executadas,
                "Tarefas avaliadas": avaliadas,
                "Quebra": quebra,
                "Meta": meta,
                "Situação": "Dentro da meta" if avaliadas and quebra <= meta else ("Sem base" if not avaliadas else "Acima da meta"),
            }
        )
    return pd.DataFrame(linhas, columns=colunas)


COLUNAS_DIMENSAO = (
    "Tarefas não executadas",
    "Tarefas executadas",
    "Tarefas avaliadas",
    "Taxa de quebra",
)


def motivos_por_dimensao(df: pd.DataFrame, dimensao: str, top_n: int = LIMITE_LINHAS_GRAFICO) -> pd.DataFrame:
    """Tarefas e taxa de quebra por categoria, ordenado pelas tarefas em quebra."""
    coluna = DIMENSOES.get(dimensao, dimensao)
    colunas = [dimensao, *COLUNAS_DIMENSAO]
    if df is None or df.empty or coluna not in df.columns:
        return pd.DataFrame(columns=colunas)
    base = df.copy()
    rotulos = clean_text(base[coluna])
    base[coluna] = rotulos.where(is_present(rotulos), "Não informado")
    elegivel = base.loc[base["Status Quebra"].isin(["Executada", "Não Executada"])]
    if elegivel.empty:
        return pd.DataFrame(columns=colunas)
    tabela = (
        elegivel.groupby(coluna)
        .agg(
            **{
                "Tarefas não executadas": ("Tarefas não executadas", "sum"),
                "Tarefas executadas": ("Tarefas executadas", "sum"),
            }
        )
        .reset_index()
        .rename(columns={coluna: dimensao})
    )
    for rotulo in ("Tarefas não executadas", "Tarefas executadas"):
        tabela[rotulo] = pd.to_numeric(tabela[rotulo], errors="coerce").fillna(0).astype(int)
    tabela["Tarefas avaliadas"] = tabela["Tarefas não executadas"] + tabela["Tarefas executadas"]
    totais_dimensao = base.groupby(coluna)["_Tarefas"].sum()
    tabela["Taxa de quebra"] = taxa_quebra(
        tabela["Tarefas não executadas"],
        tabela["Tarefas executadas"],
        total=tabela[dimensao].map(totais_dimensao),
    )
    return (
        tabela.sort_values(
            ["Tarefas não executadas", "Taxa de quebra"], ascending=[False, False], kind="stable"
        )
        .head(top_n)
        .reset_index(drop=True)[colunas]
    )


# ── Renderização ───────────────────────────────────────────────────────────


def _formatar_percentual(valor: Any) -> str:
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return "—"
    if not np.isfinite(numero):
        return "—"
    return f"{numero:.1%}".replace(".", ",")


def _badge_matriz(valor: Any, meta: float) -> str:
    """Célula da matriz com selo verde/vermelho conforme a meta de quebra."""
    if valor is None or (isinstance(valor, float) and not np.isfinite(valor)):
        return "<td><span style='color:#94A3B8;font-weight:700'>—</span></td>"
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return f"<td>{valor}</td>"
    classe = "quebra-badge-ok" if numero <= meta else "quebra-badge-nok"
    return f"<td><span class='{classe}'>{_formatar_percentual(numero)}</span></td>"


def render_matriz_executiva(matriz: pd.DataFrame) -> None:
    """Tabela matriz por monitor × segmento, com selos de meta."""
    if matriz.empty:
        st.info("Sem tarefas executadas ou não executadas para montar a matriz.")
        return
    st.markdown(
        """
        <style>
        .quebra-matriz-wrap { overflow-x: auto; border: 1px solid #E2E8F0; border-radius: 12px; }
        table.quebra-matriz { width: 100%; border-collapse: collapse; font-size: .86rem; background: #fff; }
        table.quebra-matriz th { background: #012869; color: #fff; font-weight: 700;
            padding: .6rem .7rem; text-align: center; border-bottom: 3px solid #F37C04; }
        table.quebra-matriz td { padding: .55rem .7rem; text-align: center; border-bottom: 1px solid #EEF2F7; color: #122033; }
        table.quebra-matriz td:first-child, table.quebra-matriz th:first-child { text-align: left; }
        table.quebra-matriz tbody tr:nth-child(even) { background: #F7FAFF; }
        table.quebra-matriz tr.quebra-total td { background: #EFF6FF; font-weight: 750; color: #012869; }
        .quebra-badge-ok { background: #ECFDF5; color: #166534; padding: .18rem .55rem; border-radius: 999px; font-weight: 700; }
        .quebra-badge-nok { background: #FEF2F2; color: #991B1B; padding: .18rem .55rem; border-radius: 999px; font-weight: 700; }
        </style>
        """,
        unsafe_allow_html=True,
    )
    metas = {segmento: SLA_QUEBRA_MAXIMA for segmento in (*SEGMENTOS, "Quebra Geral")}
    metas["Migração"] = SLA_MIGRACAO_MAXIMA
    linhas = ['<div class="quebra-matriz-wrap"><table class="quebra-matriz"><thead><tr>']
    linhas.extend(f"<th>{coluna}</th>" for coluna in matriz.columns)
    linhas.append("</tr></thead><tbody>")
    for _, linha in matriz.iterrows():
        total = str(linha["Monitor"]).strip().upper() == "TOTAL GERAL"
        linhas.append("<tr class='quebra-total'>" if total else "<tr>")
        for coluna in matriz.columns:
            valor = linha[coluna]
            if coluna in metas:
                linhas.append(_badge_matriz(valor, metas[coluna]))
            elif coluna in {"Tarefas", "Contratos"}:
                linhas.append(f"<td><strong>{format_integer(int(valor))}</strong></td>")
            else:
                texto = str(valor).strip()
                linhas.append(
                    f"<td>{texto if texto and texto.casefold() not in {'nan', 'none', 'na'} else '—'}</td>"
                )
        linhas.append("</tr>")
    linhas.append("</tbody></table></div>")
    st.markdown("".join(linhas), unsafe_allow_html=True)
    st.caption(
        f"Segmento pela coluna {TIPO_OS_OFICIAL} · metas: quebra ≤ 20% (≤ 25% em Migração) · "
        f"{FORMULA_QUEBRA} · uma linha por contrato (Contrato*) · "
        f"{NOMENCLATURA_TELA}"
    )


def render_tabela(
    tabela: pd.DataFrame,
    titulo: str,
    descricao: str = "",
    colunas_percentuais: tuple[str, ...] = COLUNAS_PCT,
) -> None:
    """Tabela com formatação percentual e identidade TOTALE."""
    if tabela is None or tabela.empty:
        st.info("Sem dados para exibir.")
        return
    st.markdown(f"**{titulo}**")
    if descricao:
        st.caption(descricao)
    formatos = {
        coluna: "{:.1%}"
        for coluna in tabela.columns
        if any(chave in str(coluna).upper() for chave in colunas_percentuais)
    }
    st.dataframe(
        tabela.style.format(formatos, na_rep="—"),
        hide_index=True,
        width="stretch",
    )


def render_grafico_barras(
    tabela: pd.DataFrame,
    dimensao: str,
    titulo: str,
    series: list[dict[str, Any]],
    altura_por_linha: int = 30,
) -> None:
    """Barras horizontais no padrão visual do painel (echarts)."""
    if tabela.empty:
        return
    st.echarts_chart(
        {
            "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
            "grid": {"left": 12, "right": 56, "top": 12, "bottom": 12, "containLabel": True},
            "xAxis": {"type": "value", "minInterval": 1},
            "yAxis": {
                "type": "category",
                "inverse": True,
                "data": tabela[dimensao].astype(str).tolist(),
                "axisLabel": {"width": 240, "overflow": "truncate"},
            },
            "legend": {"top": 0, "right": 0} if len(series) > 1 else None,
            "series": series,
        },
        height=min(900, max(320, 110 + altura_por_linha * len(tabela))),
        alt=titulo,
    )


def render_resumo_executivo(df: pd.DataFrame) -> None:
    """Matriz executiva + quebra por segmento + gráficos de apoio."""
    st.subheader("Resumo executivo", icon=":material/monitoring:")
    st.caption(
        f"Matriz executiva por monitor e segmento (fonte: {TIPO_OS_OFICIAL}), "
        f"meta de 20% · {FORMULA_QUEBRA}."
    )

    matriz = matriz_executiva(df)
    render_matriz_executiva(matriz)
    if not matriz.empty:
        st.download_button(
            "Baixar matriz (CSV)",
            data=matriz.to_csv(index=False, decimal=",").encode("utf-8-sig"),
            file_name="matriz_executiva_quebra.csv",
            mime="text/csv",
            icon=":material/download:",
            key="quebra_download_matriz",
        )

    st.subheader("Quebra por segmento", icon=":material/alt_route:")
    segmentos = resumo_segmentos(df)
    render_tabela(
        segmentos,
        "Segmentos da operação",
        "Migração tem meta própria (25%). Valores em tarefas (O.S. da planilha), "
        "somadas de Total de tarefas; segmentos sem tarefas avaliadas aparecem como ‘Sem base’.",
        colunas_percentuais=("Quebra", "Meta"),
    )

    st.subheader("Onde a quebra se concentra", icon=":material/report_problem:")
    dimensao = st.selectbox(
        "Detalhar quebra por",
        list(DIMENSOES),
        help="A taxa é tarefas não executadas ÷ (não executadas + executadas).",
        key="quebra_dimensao_resumo",
    )
    tabela = motivos_por_dimensao(df, dimensao)
    if tabela.empty:
        st.info("Sem tarefas executadas ou não executadas neste recorte.")
        return
    st.caption(FORMULA_QUEBRA + ".")
    render_grafico_barras(
        tabela,
        dimensao,
        f"Tarefas (O.S.) não executadas por {dimensao.lower()}",
        [
            {
                "name": "Tarefas (O.S.) não executadas",
                "type": "bar",
                "data": tabela["Tarefas não executadas"].astype(int).tolist(),
                "barMaxWidth": 26,
                "itemStyle": {"color": "#F37C04", "borderRadius": [0, 6, 6, 0]},
                "label": {"show": True, "position": "right", "color": "#012869"},
            }
        ],
    )
    render_tabela(tabela, f"Detalhamento por {dimensao.lower()}")
    st.download_button(
        f"Baixar detalhamento por {dimensao.lower()}",
        data=tabela.to_csv(index=False, decimal=",").encode("utf-8-sig"),
        file_name=f"quebra_por_{normalizar_chave(dimensao).replace(' ', '_')}.csv",
        mime="text/csv",
        icon=":material/download:",
        key="quebra_download_dimensao",
    )


def render_analise_detalhada(df: pd.DataFrame) -> None:
    """Projeções, rankings, causas raiz e fila de backoffice."""
    st.subheader("Análise detalhada", icon=":material/search:")
    st.caption("Cenários de fechamento, causa raiz e fila priorizada de backoffice.")

    with st.sidebar:
        st.markdown("---")
        st.markdown("**Filtros de projeção**")
        p_otimista = st.slider("Probabilidade otimista (%)", 0, 100, 15, step=5, key="quebra_p_ot") / 100
        p_base = st.slider("Probabilidade base (%)", 0, 100, 30, step=5, key="quebra_p_base") / 100
        p_pessimista = st.slider("Probabilidade pessimista (%)", 0, 100, 50, step=5, key="quebra_p_pess") / 100
        minimo_alocacao = int(
            st.number_input("Mínimo de tarefas alocadas", min_value=1, value=5, key="quebra_min_aloc")
        )
        if not (p_otimista <= p_base <= p_pessimista):
            st.warning("O esperado é: otimista ≤ base ≤ pessimista.")
        probabilidade = st.slider("Conversão da projeção personalizada (%)", 0, 100, 30, step=5, key="quebra_prob_personalizada") / 100

    # Padrão Resumo + Detalhe: os cinco detalhamentos empilham sem seletor.
    st.subheader("Projeções")
    for grupo in ("Monitor", "Técnico"):
        coluna = DIMENSOES[grupo]
        cenarios = tabela_cenarios(df, coluna, p_otimista, p_base, p_pessimista, minimo_alocacao)
        tabela = cenarios.rename(columns={coluna: grupo})
        render_tabela(
            tabela,
            f"Projeção por {grupo.lower()}",
            "Pendentes convertem conforme o cenário; a projeção é a quebra esperada no fechamento.",
        )
    st.caption(
        "A probabilidade aqui é a chance de o pendente virar quebra: otimista = menor quebra futura."
    )
    st.divider()
    st.subheader("Projeção personalizada")
    colunas = st.columns(2)
    with colunas[0]:
        grupo = st.selectbox(
            "Agrupar por",
            list(DIMENSOES),
            key="quebra_grupo_personalizada",
        )
    with colunas[1]:
        st.metric("Meta de quebra", format_percent(SLA_QUEBRA_MAXIMA))
    tabela = projetar(df, probabilidade, DIMENSOES[grupo], minimo_alocacao)
    render_tabela(
        tabela,
        f"Projeção por {grupo.lower()}",
        "Conversão necessária = quanto do pendente precisa executar para ficar na meta.",
    )
    if not tabela.empty:
        total = len(tabela)
        dentro = int(tabela["Status Meta"].eq("Dentro da meta").sum())
        atencao = int(tabela["Status Meta"].eq("Atenção").sum())
        critico = int(total - dentro - atencao)
        colunas_kpi = st.columns(4)
        colunas_kpi[0].metric("Dentro da meta", f"{dentro} ({dentro / total:.0%})")
        colunas_kpi[1].metric("Atenção", f"{atencao} ({atencao / total:.0%})")
        colunas_kpi[2].metric("Crítico", f"{critico} ({critico / total:.0%})")
        colunas_kpi[3].metric(
            "Conversão média necessária",
            format_percent(float(tabela["Conversão Necessária"].mean())),
        )
    st.divider()
    st.subheader("Rankings")
    for grupo in ("Técnico", "Monitor", "Cidade"):
        tabela = motivos_por_dimensao(df, grupo, top_n=LIMITE_LINHAS_GRAFICO)
        render_tabela(
            tabela,
            f"Ranking por {grupo.lower()}",
            "Ordenado pelas tarefas não executadas.",
        )
    st.divider()
    st.subheader("Causas raiz")
    pareto = causa_raiz(df, top_n=LIMITE_LINHAS_GRAFICO)
    if pareto.empty:
        st.info("Nenhuma tarefa não executada neste recorte.")
    else:
        render_grafico_barras(
            pareto,
            "Motivo de Baixa",
            "Pareto de motivos de quebra",
            [
                {
                    "name": "Tarefas (O.S.) não executadas",
                    "type": "bar",
                    "data": pareto["Tarefas"].astype(int).tolist(),
                    "barMaxWidth": 26,
                    "itemStyle": {"color": "#012869", "borderRadius": [0, 6, 6, 0]},
                    "label": {"show": True, "position": "right", "color": "#012869"},
                }
            ],
        )
        render_tabela(
            pareto,
            "Pareto de motivos",
            "Percentual sobre todas as tarefas não executadas do recorte.",
        )
        st.download_button(
            "Baixar causas raiz (CSV)",
            data=pareto.to_csv(index=False, decimal=",").encode("utf-8-sig"),
            file_name="causas_raiz_quebra.csv",
            mime="text/csv",
            icon=":material/download:",
            key="quebra_download_pareto",
        )
    st.divider()
    st.subheader("Backoffice")
    fila = fila_backoffice(df)
    render_tabela(
        fila,
        "Fila priorizada",
        "Tudo em tarefas (O.S.). Prioridade = 2 × não executadas + 1 × pendentes. "
        "Crítico ≥ 20 · Alta ≥ 10 · Média ≥ 5.",
        colunas_percentuais=(),
    )
    if not fila.empty:
        st.download_button(
            "Baixar fila (CSV)",
            data=fila.to_csv(index=False, decimal=",").encode("utf-8-sig"),
            file_name="fila_backoffice_quebra.csv",
            mime="text/csv",
            icon=":material/download:",
            key="quebra_download_fila",
        )


def render_auditoria(df: pd.DataFrame, source_name: str) -> None:
    """Rastreabilidade do tratamento aplicado à base carregada."""
    st.subheader("Auditoria", icon=":material/rule:")
    st.caption("Como as linhas carregadas se transformaram em contratos (O.S.) classificados.")

    work_orders = clean_text(df["Número da WO"])
    total_os = int(work_orders.nunique())
    duplicadas = int(len(df) - total_os)
    sem_tipo = int(df["_Segmento"].eq("Outros").sum())
    sem_motivo = int(
        df.loc[df["Status Quebra"].eq("Não Executada"), "Motivo da quebra"]
        .eq("Sem código / motivo informado")
        .sum()
    )
    tabela = pd.DataFrame(
        [
            ("Arquivo de origem", source_name),
            ("Contratos analisados", format_integer(total_os)),
            ("Linhas repetidas do mesmo contrato consolidadas", format_integer(max(duplicadas, 0))),
            (
                f"Tarefas (O.S.) da coluna {PESO_TAREFAS} (soma)",
                format_integer(int(df["_Tarefas"].sum())),
            ),
            ("Tarefas executadas", format_integer(contar(df, df["Status Quebra"].eq("Executada")))),
            (
                "Tarefas (O.S.) não executadas — quebra",
                format_integer(contar(df, df["Status Quebra"].eq("Não Executada"))),
            ),
            ("Tarefas pendentes / em rota", format_integer(contar(df, df["Status Quebra"].eq("Pendente")))),
            (
                f"Contratos no segmento Outros (fonte: {TIPO_OS_OFICIAL})",
                format_integer(sem_tipo),
            ),
            ("Contratos sem código de baixa (quebra)", format_integer(sem_motivo)),
        ],
        columns=["Etapa", "Resultado"],
    )
    st.dataframe(tabela, hide_index=True, width="stretch")
    st.caption(
        "A quebra é calculada em tarefas (O.S. da planilha): cada contrato pesa o seu "
        "Total de tarefas, contado uma única vez por contrato."
    )
    st.caption(
        "A coluna de status da O.S. da planilha (quando presente) é usada apenas como "
        "conferência: a classificação oficial segue os códigos de baixa de data/base/baixas.tsv."
    )
    st.caption(
        "Contratos vazios e atividades suspensas/canceladas já são removidos em main.prepare_activities "
        "antes de chegar a esta página."
    )


def conferencia_status(df: pd.DataFrame) -> pd.DataFrame:
    """Compara a classificação da página com a coluna 'Status da O.S 1', se houver."""
    colunas = ["Status da O.S.", "Classificação da página", "Contratos", "Tarefas"]
    coluna = _coluna(list(df.columns), ("Status da O.S 1", "Status da O.S."))
    if coluna is None:
        return pd.DataFrame(columns=colunas)
    comparacao = pd.DataFrame(
        {
            "Status da O.S.": clean_text(df[coluna]),
            "Classificação da página": df["Status Quebra"],
        }
    )
    comparacao = comparacao.loc[
        comparacao["Status da O.S."].ne("") & comparacao["Classificação da página"].ne("Pendente")
    ]
    if comparacao.empty:
        return pd.DataFrame(columns=colunas)
    return (
        comparacao.assign(Tarefas=df.loc[comparacao.index, "_Tarefas"])
        .groupby(["Status da O.S.", "Classificação da página"])
        .agg(Contratos=("Tarefas", "size"), Tarefas=("Tarefas", "sum"))
        .reset_index()
        .sort_values("Tarefas", ascending=False, kind="stable")
    )


# ── Entrada da página ──────────────────────────────────────────────────────


def render_quebra_geral(
    activities: pd.DataFrame,
    source_name: str,
    selected_date: str = "",
) -> None:
    """Página completa: KPIs, navegação por seções e exportação."""
    base = preparar_base(activities)
    # O título "Quebra Geral" é do shell da página (components.layout);
    # aqui ficam apenas contexto, KPIs e as análises.
    if base.empty:
        st.info("Não há contratos (Contrato*) preenchidos para analisar a quebra.")
        return

    executadas = contar(base, base["Status Quebra"].eq("Executada"))
    nao_executadas = contar(base, base["Status Quebra"].eq("Não Executada"))
    pendentes = contar(base, base["Status Quebra"].eq("Pendente"))
    avaliadas = executadas + nao_executadas
    quebra = float(
        taxa_quebra(nao_executadas, executadas, total=contar(base))
    )
    monitores = int(base["_QuebraMonitor"].nunique())
    segmentos_presentes = [segmento for segmento in SEGMENTOS if base["_Segmento"].eq(segmento).any()]

    contexto = [
        f"Contratos: {format_integer(contar_os(base))}",
        f"Tarefas (O.S. da planilha): {format_integer(contar(base))}",
        f"{monitores} monitores",
    ]
    if selected_date:
        contexto.append(f"data {selected_date}")
    if segmentos_presentes:
        contexto.append(", ".join(segmentos_presentes))
    st.caption(" · ".join(contexto))
    st.caption(
        f"{NOMENCLATURA_TELA} · segmento: Os_Migração/Tipo de Atividade+PME "
        f"(fallback {SEGMENTO_COLUNA}/{TIPO_OS_OFICIAL}) · "
        f"unidade: Total (O.S.) · {FORMULA_QUEBRA}."
    )

    grade_kpis(
        [
            ("Tarefas (O.S.) avaliadas", format_integer(avaliadas), "blue"),
            ("Tarefas (O.S.) não executadas", format_integer(nao_executadas), "orange"),
            ("Taxa de quebra", format_percent(quebra), "red" if quebra > SLA_QUEBRA_MAXIMA else "green"),
            ("Tarefas (O.S.) pendentes / em rota", format_integer(pendentes), "navy"),
            (
                "Meta de quebra",
                format_percent(SLA_QUEBRA_MAXIMA),
                "green" if quebra <= SLA_QUEBRA_MAXIMA else "orange",
            ),
        ]
    )

    # Padrão Resumo + Detalhe: a aba Resumo concentra a matriz executiva;
    # a aba Detalhe empilha a análise e a auditoria sem seletor.
    resumo_tab, detalhe_tab = st.tabs(
        [
            ":material/analytics: Resumo",
            ":material/groups: Detalhe",
        ]
    )
    with resumo_tab:
        render_resumo_executivo(base)
    with detalhe_tab:
        render_analise_detalhada(base)
        st.divider()
        render_auditoria(base, source_name)
        conferencia = conferencia_status(base)
        if not conferencia.empty:
            st.markdown("**Conferência com a coluna de status da planilha**")
            render_tabela(conferencia, "Status da planilha × classificação da página", colunas_percentuais=())

    secao(
        "Exportação",
        "Base classificada por contrato, com Total de tarefas (O.S. da planilha), "
        "segmento, monitor e status de quebra.",
    )
    colunas_export = [
        coluna
        for coluna in (
            "Número da WO",
            "Contrato",
            "Data",
            "Recurso",
            "Login do Técnico",
            "_QuebraMonitor",
            "Cidade",
            "_EquipeBase",
            "Tipo de Atividade.1",
            PESO_TAREFAS,
            "_Segmento",
            "Status Quebra",
            "Tarefas executadas",
            "Tarefas não executadas",
            "Tarefas pendentes",
            "Motivo da quebra",
            "_Baixa",
            "_StatusBaixa",
        )
        if coluna in base.columns
    ]
    exportacao = base[colunas_export].rename(
        columns={
            "_QuebraMonitor": "Monitor",
            "_EquipeBase": "Base",
            "_Segmento": "Segmento",
            "Status Quebra": "Status da quebra",
            # Nomenclatura da operação: contrato é a O.S. e Total de tarefas são
            # as O.S. da planilha.
            "Número da WO": "Contrato (WO)",
            PESO_TAREFAS: "Tarefas (O.S.)",
        }
    )
    st.dataframe(exportacao, hide_index=True, width="stretch", height=320)
    st.download_button(
        "Baixar base classificada (CSV)",
        data=exportacao.to_csv(index=False, decimal=",").encode("utf-8-sig"),
        file_name="quebra_geral_base_classificada.csv",
        mime="text/csv",
        icon=":material/download:",
        key="quebra_download_base",
    )



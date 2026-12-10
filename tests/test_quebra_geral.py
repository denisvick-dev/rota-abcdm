"""Testes da página Quebra Geral (baseada na página homônima do Painel TOTALE)."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from quebra_geral import (
    FORMULA_QUEBRA,
    SLA_QUEBRA_MAXIMA,
    TIPO_OS_OFICIAL,
    causa_raiz,
    classificar_segmento,
    fila_backoffice,
    matriz_executiva,
    motivos_por_dimensao,
    preparar_base,
    projetar,
    resumo_segmentos,
    tabela_cenarios,
    taxa_quebra,
)


def base_exemplo() -> pd.DataFrame:
    """Base no formato entregue por main.prepare_activities + add_team_metadata."""
    return pd.DataFrame(
        {
            "Número da WO": [
                "WO1", "WO1", "WO2", "WO3", "WO4", "WO5", "WO6", "WO7", "WO8", "WO9", "WO10",
            ],
            "Recurso": [
                "ANA", "ANA", "ANA", "ANA", "ANA", "BIA", "BIA", "BIA", "BIA", "BIA", "BIA",
            ],
            "Status da Atividade": [
                "concluído", "concluído", "não concluído", "pendente", "concluído",
                "concluído", "concluído", "em rota", "concluído", "não concluído", "pendente",
            ],
            "_StatusBaixa": [
                "Executada", "Executada", "Não Executada", "Não mapeado", "Executada",
                "Executada", "Executada", "Não mapeado", "Executada", "Não Executada", "Não mapeado",
            ],
            "_Baixa": [
                "409 - SERVICO CONCLUIDO", "409 - SERVICO CONCLUIDO", "106 - Cliente Ausente",
                "Não informado", "409 - SERVICO CONCLUIDO", "409 - SERVICO CONCLUIDO",
                "409 - SERVICO CONCLUIDO", "Não informado", "477 - INSTALACAO MESH CABEADA",
                "125 - CLIENTE DESISTE DA AGENDA", "Não informado",
            ],
            "Tipo O.S 1": [
                "1 - ADESAO - INSTALACAO DE ASSINATURA",
                "1 - ADESAO - INSTALACAO DE ASSINATURA",
                "1 - ADESAO - INSTALACAO DE ASSINATURA",
                "24 - MUDANCA DE PACOTE",
                "24 - MUDANCA DE PACOTE",
                "148 - TROCA DECODER",
                "148 - TROCA DECODER",
                "24 - MUDANCA DE PACOTE",
                "69 - RETORNO DE CREDENCIADA",
                "1 - ADESAO - INSTALACAO DE ASSINATURA",
                "69 - RETORNO DE CREDENCIADA",
            ],
            "Habilidade de Trabalho": [
                "Instalacao(1/100), PON(1/100)",
                "Instalacao(1/100), PON(1/100)",
                "Instalacao(1/100), PON(1/100)",
                "PON(1/100)",
                "PON(1/100)",
                "PON(1/100)",
                "PON(1/100)",
                "PON(1/100)",
                "PON(1/100)",
                "Instalacao(1/100), PME(1/100)",
                "PON(1/100)",
            ],
            "Cidade": [
                "SANTO ANDRE", "SANTO ANDRE", "DIADEMA", "DIADEMA", "DIADEMA",
                "SAO BERNARDO DO CAMPO", "SAO BERNARDO DO CAMPO", "SAO BERNARDO DO CAMPO",
                "SAO BERNARDO DO CAMPO", "DIADEMA", "DIADEMA",
            ],
            "_EquipeMonitor": [
                "MONITOR 1", "MONITOR 1", "MONITOR 1", "MONITOR 1", "MONITOR 1",
                "MONITOR 2", "MONITOR 2", "MONITOR 2", "MONITOR 2", "MONITOR 2", "MONITOR 2",
            ],
            "_EquipeBase": ["NET-ABCDM"] * 11,
        }
    )


def test_classificar_segmento_segue_os_codigos_do_tipo_os():
    assert classificar_segmento("1 - ADESAO - INSTALACAO DE ASSINATURA", "") == "Novos Domicílios"
    assert classificar_segmento("24 - MUDANCA DE PACOTE", "PON(1/100)") == "Migração"
    assert classificar_segmento("12 - MUDANCA DE ENDERECO - INSTALAR ASSINATURA", "") == "Migração"
    assert classificar_segmento("51 - ADESAO - INSTALACAO DE ASSINATURA DIGITAL", "PME(1/100)") == "PME"
    assert classificar_segmento("148 - TROCA DECODER", "") == "Outros"
    assert classificar_segmento("", "") == "Outros"


def test_preparar_base_conta_uma_os_por_wo_e_prioriza_execucao():
    base = preparar_base(base_exemplo())
    # WO1 aparece duas vezes na base e deve contar uma única vez.
    assert base["Número da WO"].is_unique
    assert len(base) == 10
    assert base.loc[base["Número da WO"].eq("WO1"), "Status Quebra"].iloc[0] == "Executada"
    assert base["Status Quebra"].value_counts().to_dict() == {
        "Executada": 5,
        "Não Executada": 2,
        "Pendente": 3,
    }


def test_preparar_base_sem_wo_retorna_vazio():
    assert preparar_base(pd.DataFrame()).empty
    sem_wo = base_exemplo().drop(columns="Número da WO")
    assert preparar_base(sem_wo).empty
    vazia = base_exemplo().assign(**{"Número da WO": ""})
    assert preparar_base(vazia).empty


def test_matriz_executiva_tem_segmentos_total_geral_e_taxa_correta():
    matriz = matriz_executiva(preparar_base(base_exemplo()))
    assert list(matriz.columns) == [
        "Monitor", "Novos Domicílios", "PME", "Migração", "Outros", "Quebra Geral", "Total de O.S.",
    ]
    assert matriz["Monitor"].iloc[-1] == "TOTAL GERAL"
    assert matriz["Total de O.S."].iloc[-1] == 10
    total = float(matriz["Quebra Geral"].iloc[-1])
    assert np.isclose(total, 2 / 7)
    # MONITOR 1: 2 executadas (WO1, WO4) e 1 improdutiva (WO2) entre as avaliadas.
    monitor_1 = matriz.loc[matriz["Monitor"].eq("MONITOR 1")].iloc[0]
    assert np.isclose(float(monitor_1["Quebra Geral"]), 1 / 3)
    # Segmentos sem O.S. avaliadas no monitor ficam sem valor (—), não em 0%.
    assert np.isnan(monitor_1["PME"])


def test_resumo_segmentos_aplica_meta_de_migracao():
    resumo = resumo_segmentos(preparar_base(base_exemplo()))
    migracao = resumo.loc[resumo["Segmento"].eq("Migração")].iloc[0]
    assert float(migracao["Meta"]) == 0.25
    assert float(migracao["Quebra"]) == 0.0  # nenhuma O.S. de migração não executada
    assert {linha for linha in resumo["Situação"]} <= {"Dentro da meta", "Acima da meta", "Sem base"}


def test_tabela_cenarios_converte_pendentes_em_quebra_esperada():
    base = preparar_base(base_exemplo())
    cenarios = tabela_cenarios(base, "_QuebraMonitor", 0.15, 0.30, 0.50, minimo_alocacao=1)
    assert cenarios["Fechamento Otimista"].le(cenarios["Fechamento Base"]).all()
    assert cenarios["Fechamento Base"].le(cenarios["Fechamento Pessimista"]).all()
    monitor_1 = cenarios.loc[cenarios["_QuebraMonitor"].eq("MONITOR 1")].iloc[0]
    # 1 improdutiva + 1 pendente × 30% (base) sobre as 4 O.S. alocadas.
    assert np.isclose(float(monitor_1["Fechamento Base"]), (1 + 1 * 0.30) / 4)
    assert float(monitor_1["Alocado"]) == 4
    filtrado = tabela_cenarios(base, "_QuebraMonitor", 0.15, 0.30, 0.50, minimo_alocacao=50)
    assert filtrado.empty


def test_projetar_classifica_status_da_meta():
    projecao = projetar(preparar_base(base_exemplo()), 0.30, "_QuebraMonitor", minimo_alocacao=1)
    assert set(projecao["Status Meta"]) <= {"Dentro da meta", "Atenção", "Crítico", "Muito crítico"}
    assert projecao["Conversão Necessária"].between(0, 1).all()
    assert projetar(pd.DataFrame(), 0.3, "_QuebraMonitor").empty


def test_causa_raiz_e_pareto_dos_motivos():
    pareto = causa_raiz(preparar_base(base_exemplo()))
    assert pareto["Volume"].sum() == 2
    assert pareto["% do Total"].iloc[0] == 0.5
    assert pareto["Acumulado"].iloc[-1] == 1.0
    assert pareto.iloc[0]["Motivo de Baixa"] in {
        "106 - Cliente Ausente",
        "125 - CLIENTE DESISTE DA AGENDA",
    }


def test_fila_backoffice_ordena_por_prioridade():
    fila = fila_backoffice(preparar_base(base_exemplo()))
    assert not fila.empty
    assert fila["Prioridade"].is_monotonic_decreasing
    assert (fila["Prioridade"] == fila["Não Executada"] * 2 + fila["Pendente"]).all()


def test_motivos_por_dimensao_ignora_vazios_e_calcula_taxa():
    tabela = motivos_por_dimensao(preparar_base(base_exemplo()), "Monitor")
    assert list(tabela.columns) == ["Monitor", "O.S. improdutivas", "O.S. executadas", "O.S. avaliadas", "Taxa de quebra"]
    assert tabela["O.S. avaliadas"].sum() == 7
    assert tabela["O.S. improdutivas"].sum() == 2
    # MONITOR 1: 1/4 · MONITOR 2: 1/3.
    assert np.isclose(tabela["Taxa de quebra"].sum(), 1 / 4 + 1 / 3)


def test_pagina_esta_na_navegacao_do_painel():
    fonte = (ROOT / "main.py").read_text(encoding="utf-8")
    assert '"Quebra Geral"' in fonte
    assert "from quebra_geral import render_quebra_geral" in fonte
    assert "render_quebra_geral(" in fonte
    assert SLA_QUEBRA_MAXIMA == 0.20


def test_fonte_unica_do_segmento_e_tipo_os_1():
    assert TIPO_OS_OFICIAL == "Tipo O.S 1"
    # A coluna "Tipo de O.S" original vem vazia: o segmento sai do Tipo O.S 1.
    base = base_exemplo()
    base["Tipo de O.S"] = ""
    preparada = preparar_base(base)
    assert (preparada["_Segmento"] != "Outros").sum() == 6
    # Sem o Tipo O.S 1 não há segmentação confiável: tudo cai em Outros.
    sem_tipo = preparar_base(base.drop(columns="Tipo O.S 1"))
    assert set(sem_tipo["_Segmento"]) == {"Outros"}


def test_formula_quebra_e_nao_executadas_sobre_avaliadas():
    assert FORMULA_QUEBRA == "Quebra = Não executadas ÷ (Não executadas + Executadas)"
    assert taxa_quebra(2, 6) == 0.25
    assert taxa_quebra(0, 0) == 0.0
    serie = taxa_quebra(pd.Series([1, 0]), pd.Series([3, 0]))
    assert serie.tolist() == [0.25, 0.0]


def test_rotulos_mostram_fonte_e_formula():
    fonte = (ROOT / "quebra_geral.py").read_text(encoding="utf-8")
    assert "{TIPO_OS_OFICIAL}" in fonte
    assert "{FORMULA_QUEBRA}" in fonte

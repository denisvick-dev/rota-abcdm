"""Testes da página Quebra Geral (baseada na página homônima do Painel TOTALE)."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app_pages.quebra_geral import (
    FORMULA_QUEBRA,
    SLA_QUEBRA_MAXIMA,
    TIPO_OS_OFICIAL,
    causa_raiz,
    classificar_segmento,
    contar,
    contar_os,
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
    """Base no formato entregue por main.prepare_activities + add_team_metadata.

    Tarefas: WOs executadas = 2 + 1 + 1 + 1 + 1 = 6; não executadas = 2 + 1 = 3.
    """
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
            # Peso da O.S. no cálculo: a quebra é em tarefas, não em O.S.
            # WO1 aparece duas vezes e repete o mesmo Total de tarefas.
            "Total de tarefas": [2, 2, 2, 1, 1, 1, 1, 1, 1, 1, 1],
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
    # Tarefas por status (Total de tarefas conta uma única vez por O.S.).
    assert base["Tarefas executadas"].sum() == 6
    assert base["Tarefas não executadas"].sum() == 3
    assert base["Tarefas pendentes"].sum() == 3
    assert base["_Tarefas"].sum() == 12


def test_preparar_base_sem_wo_retorna_vazio():
    assert preparar_base(pd.DataFrame()).empty
    sem_wo = base_exemplo().drop(columns="Número da WO")
    assert preparar_base(sem_wo).empty
    vazia = base_exemplo().assign(**{"Número da WO": ""})
    assert preparar_base(vazia).empty


def test_matriz_executiva_tem_segmentos_total_geral_e_taxa_correta():
    matriz = matriz_executiva(preparar_base(base_exemplo()))
    assert list(matriz.columns) == [
        "Monitor", "Novos Domicílios", "PME", "Migração", "Outros", "Quebra Geral", "Tarefas", "Contratos",
    ]
    assert matriz["Monitor"].iloc[-1] == "TOTAL GERAL"
    assert matriz["Contratos"].iloc[-1] == 10
    assert matriz["Tarefas"].iloc[-1] == 12
    # TOTAL GERAL: Σ Improdutivo / Σ Total = 3 / 12 = 25%.
    assert np.isclose(float(matriz["Quebra Geral"].iloc[-1]), 3 / 12)
    # MONITOR 1: não executadas 2 sobre Σ Total 6 → 33,3%.
    monitor_1 = matriz.loc[matriz["Monitor"].eq("MONITOR 1")].iloc[0]
    assert np.isclose(float(monitor_1["Quebra Geral"]), 2 / 6)
    # Segmentos sem tarefas avaliadas no monitor ficam sem valor (—), não em 0%.
    assert np.isnan(monitor_1["PME"])


def test_resumo_segmentos_aplica_meta_de_migracao():
    resumo = resumo_segmentos(preparar_base(base_exemplo()))
    migracao = resumo.loc[resumo["Segmento"].eq("Migração")].iloc[0]
    assert float(migracao["Meta"]) == 0.25
    assert float(migracao["Quebra"]) == 0.0  # nenhuma tarefa de migração não executada
    assert "Tarefas avaliadas" in resumo.columns
    assert int(resumo["Tarefas executadas"].sum()) == 6
    assert int(resumo["Tarefas não executadas"].sum()) == 3
    assert {linha for linha in resumo["Situação"]} <= {"Dentro da meta", "Acima da meta", "Sem base"}


def test_tabela_cenarios_converte_pendentes_em_quebra_esperada():
    base = preparar_base(base_exemplo())
    cenarios = tabela_cenarios(base, "_QuebraMonitor", 0.15, 0.30, 0.50, minimo_alocacao=1)
    assert cenarios["Fechamento Otimista"].le(cenarios["Fechamento Base"]).all()
    assert cenarios["Fechamento Base"].le(cenarios["Fechamento Pessimista"]).all()
    monitor_1 = cenarios.loc[cenarios["_QuebraMonitor"].eq("MONITOR 1")].iloc[0]
    # Tarefas: 2 não executadas + 1 pendente × 30% (base) sobre 6 alocadas.
    assert float(monitor_1["Alocado"]) == 6
    assert np.isclose(float(monitor_1["Fechamento Base"]), (2 + 1 * 0.30) / 6)
    filtrado = tabela_cenarios(base, "_QuebraMonitor", 0.15, 0.30, 0.50, minimo_alocacao=50)
    assert filtrado.empty


def test_projetar_classifica_status_da_meta():
    projecao = projetar(preparar_base(base_exemplo()), 0.30, "_QuebraMonitor", minimo_alocacao=1)
    assert set(projecao["Status Meta"]) <= {"Dentro da meta", "Atenção", "Crítico", "Muito crítico"}
    assert projecao["Conversão Necessária"].between(0, 1).all()
    assert projetar(pd.DataFrame(), 0.3, "_QuebraMonitor").empty


def test_causa_raiz_e_pareto_dos_motivos():
    pareto = causa_raiz(preparar_base(base_exemplo()))
    # 2 tarefas (WO2) + 1 tarefa (WO9).
    assert pareto["Tarefas"].sum() == 3
    assert pareto.iloc[0]["Motivo de Baixa"] == "106 - Cliente Ausente"
    assert int(pareto["Tarefas"].iloc[0]) == 2
    assert np.isclose(float(pareto["% do Total"].iloc[0]), 2 / 3)
    assert np.isclose(float(pareto["Acumulado"].iloc[-1]), 1.0)


def test_fila_backoffice_ordena_por_prioridade():
    fila = fila_backoffice(preparar_base(base_exemplo()))
    assert not fila.empty
    assert fila["Prioridade"].is_monotonic_decreasing
    assert (fila["Prioridade"] == fila["Não Executada"] * 2 + fila["Pendente"]).all()


def test_motivos_por_dimensao_ignora_vazios_e_calcula_taxa():
    tabela = motivos_por_dimensao(preparar_base(base_exemplo()), "Monitor")
    assert list(tabela.columns) == [
        "Monitor",
        "Tarefas não executadas",
        "Tarefas executadas",
        "Tarefas avaliadas",
        "Taxa de quebra",
    ]
    assert tabela["Tarefas avaliadas"].sum() == 9
    assert tabela["Tarefas não executadas"].sum() == 3
    # MONITOR 1: 2/6 · MONITOR 2: 1/6 (não executadas sobre Σ Total).
    assert np.isclose(tabela["Taxa de quebra"].sum(), 2 / 6 + 1 / 6)


def test_quebra_geral_tem_pagina_propria():
    pagina = (ROOT / "pages" / "3_Quebra.py").read_text(encoding="utf-8")
    assert "from app_pages.quebra_geral import render_quebra_geral" in pagina
    assert "render_quebra_geral(" in pagina
    # A antiga pagina de Atividades (onde a Quebra era uma aba) foi extinta.
    assert not (ROOT / "app_pages" / "atividades.py").exists()
    assert SLA_QUEBRA_MAXIMA == 0.20


def test_segmento_prefere_coluna_segmento_e_cai_para_tipo_os_1():
    assert TIPO_OS_OFICIAL == "Tipo O.S 1"
    # Sem a coluna Segmento, vale o Tipo O.S 1 (o "Tipo de O.S" vem vazio).
    base = base_exemplo()
    base["Tipo de O.S"] = ""
    preparada = preparar_base(base)
    assert (preparada["_Segmento"] != "Outros").sum() == 6
    # Sem o Tipo O.S 1 não há segmentação confiável: tudo cai em Outros.
    sem_tipo = preparar_base(base.drop(columns="Tipo O.S 1"))
    assert set(sem_tipo["_Segmento"]) == {"Outros"}
    # Com a coluna Segmento preenchida, ela é a fonte primária do segmento.
    com_segmento = base.copy()
    com_segmento["Segmento"] = "Migração"
    assert set(preparar_base(com_segmento)["_Segmento"]) == {"Migração"}


def test_formula_quebra_e_improdutivo_sobre_total():
    assert FORMULA_QUEBRA == "Quebra = Σ Improdutivo ÷ Σ Total"
    assert taxa_quebra(2, 6) == 0.25
    assert taxa_quebra(2, 6, total=16) == 0.125
    assert taxa_quebra(0, 0) == 0.0
    serie = taxa_quebra(pd.Series([1, 0]), pd.Series([3, 0]))
    assert serie.tolist() == [0.25, 0.0]


def test_rotulos_mostram_fonte_e_formula():
    fonte = (ROOT / "app_pages" / "quebra_geral.py").read_text(encoding="utf-8")
    assert "{TIPO_OS_OFICIAL}" in fonte
    assert "{FORMULA_QUEBRA}" in fonte


def test_total_de_tarefas_pesa_por_os_sem_somar_linhas_repetidas():
    base = base_exemplo()
    # WO1 repetida com o mesmo Total de tarefas: não pode duplicar o peso.
    pesada = preparar_base(base)
    assert pesada.loc[pesada["Número da WO"].eq("WO1"), "_Tarefas"].sum() == 2
    # Sem a coluna, cada O.S. vale 1 tarefa (mesmo comportamento de antes).
    sem_coluna = preparar_base(base.drop(columns="Total de tarefas"))
    assert sem_coluna["_Tarefas"].tolist() == [1] * 10
    assert contar(sem_coluna) == 10
    assert contar(sem_coluna, sem_coluna["Status Quebra"].eq("Não Executada")) == 2


def test_contar_os_vs_contar_tarefas():
    base = preparar_base(base_exemplo())
    assert contar_os(base) == 10
    assert contar(base) == 12
    assert contar(base, base["Status Quebra"].eq("Executada")) == 6


def test_nomenclatura_contratos_os_quebra():
    """Contratos = Contrato*, O.S. = Total, Quebra = Improdutivo/Total."""
    from app_pages.quebra_geral import NOMENCLATURA_TELA, PESO_TAREFAS

    assert PESO_TAREFAS == "Total de tarefas"
    assert NOMENCLATURA_TELA == (
        "Nomenclatura: Contratos = Contrato* · O.S. = Total · "
        "Quebra = Improdutivo/Total"
    )
    matriz = matriz_executiva(preparar_base(base_exemplo()))
    # A matriz mostra contratos e tarefas (nunca "O.S." solto como quantidade).
    assert {"Tarefas", "Contratos"} <= set(matriz.columns)
    fonte = (ROOT / "app_pages" / "quebra_geral.py").read_text(encoding="utf-8")
    assert "{NOMENCLATURA_TELA}" in fonte


def test_contrato_vazio_faz_fallback_para_numero_da_wo():
    from app_pages.quebra_geral import _coluna_contratos

    base = pd.DataFrame(
        {
            "Contrato*": ["", " "],
            "Número da WO": ["WO1", "WO2"],
        }
    )
    assert _coluna_contratos(base) == "Número da WO"


def test_total_tem_prioridade_sobre_total_de_tarefas():
    from app_pages.quebra_geral import _peso_tarefas

    base = pd.DataFrame(
        {
            "Total": [4, 2],
            "Total de tarefas": [40, 20],
        }
    )
    assert _peso_tarefas(base).tolist() == [4, 2]


def test_quebra_ponderada_improdutivo_sobre_total():
    base = preparar_base(
        pd.DataFrame(
            {
                "Número da WO": ["WO1", "WO2"],
                "Contrato*": ["C1", "C1"],
                "Status da Atividade": ["concluido", "pendente"],
                "_StatusBaixa": ["Executada", "Não Executada"],
                "Total": [4, 2],
                "Improdutivo": [1, 2],
            }
        )
    )
    assert contar_os(base) == 1  # Contrato* distinto (não a WO)
    assert contar(base) == 6  # Σ Total
    assert int(base["Tarefas não executadas"].sum()) == 3  # Σ Improdutivo
    assert int(base["Tarefas executadas"].sum()) == 3
    assert (
        taxa_quebra(
            int(base["Tarefas não executadas"].sum()),
            int(base["Tarefas executadas"].sum()),
            total=contar(base),
        )
        == 0.5
    )


def test_peso_prefere_total_quando_ambas_existem_e_motivo_externo_prevalece():
    base = preparar_base(
        pd.DataFrame(
            {
                "Número da WO": ["WO1", "WO2"],
                "Contrato*": ["C1", "C2"],
                "Status da Atividade": ["concluido", "pendente"],
                "_StatusBaixa": ["Executada", "Não Executada"],
                "_Baixa": ["409 - SERVICO CONCLUIDO", "106 - CLIENTE AUSENTE"],
                "Total": [4, 2],
                "Total de tarefas": [10, 10],
                "Motivo de Fechamento Externo": ["", "Cliente ausente - portão trancado"],
            }
        )
    )
    # O.S. = coluna Total (não o Total de tarefas) quando as duas existem.
    assert int(base["_Tarefas"].sum()) == 6
    nao_exec = base.loc[base["Status Quebra"].eq("Não Executada")]
    assert nao_exec["Motivo da quebra"].iloc[0] == "Cliente ausente - portão trancado"


def test_concluiu_atividade_marca_executada_na_quebra():
    base = preparar_base(
        pd.DataFrame(
            {
                "Número da WO": ["WO1"],
                "Contrato*": ["C1"],
                "Status da Atividade": ["em rota"],
                "Concluiu Atividade": ["Sim"],
                "Total": [3],
            }
        )
    )
    assert base["Status Quebra"].iloc[0] == "Executada"


def test_segmento_pme_e_migracao_pelas_colunas_explicitas():
    def _base(extra: dict) -> pd.DataFrame:
        dados = {
            "Número da WO": ["WO1"],
            "Contrato*": ["C1"],
            "Status da Atividade": ["pendente"],
            "Tipo O.S 1": ["1 - ADESAO - INSTALACAO DE ASSINATURA"],
            "Total": [2],
        }
        dados.update(extra)
        return preparar_base(pd.DataFrame(dados))

    # Os_Migração = Verdadeiro vence qualquer outra fonte.
    assert _base({"Os_Migração": ["Verdadeiro"]})["_Segmento"].iloc[0] == "Migração"
    # Tipo de Atividade = Novos Domicílios + PME = Sim -> PME.
    assert (
        _base({"Tipo de Atividade.1": ["Novos Domicílios"], "PME": ["Sim"]})[
            "_Segmento"
        ].iloc[0]
        == "PME"
    )
    # Novos Domicílios sem PME = Sim permanece Novos Domicílios.
    assert (
        _base({"Tipo de Atividade.1": ["Novos Domicílios"], "PME": ["Não"]})[
            "_Segmento"
        ].iloc[0]
        == "Novos Domicílios"
    )
    # Sem as colunas explícitas, vale o fallback (Segmento/Tipo O.S 1).
    assert _base({"Segmento": ["PME"]})["_Segmento"].iloc[0] == "PME"

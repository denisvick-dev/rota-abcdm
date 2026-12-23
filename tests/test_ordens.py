"""Regra única de O.S.: classificação, peso, repetição e totais."""

from __future__ import annotations

import pandas as pd
import pytest

from services.base_diaria import load_activities
from services.ordens import (
    MOTIVO_PARCIAL,
    classificar_resultado,
    coluna_de_contrato,
    listar_ordens,
    preparar_ordens,
    somar_por,
    taxa_quebra,
    totais,
)
from services.quebra import (
    fila_backoffice,
    matriz_executiva,
    motivos,
    ranking,
    resumo_segmentos,
)
from services.volumetria import tabela_equipes, tabela_tecnicos
from services.whatsapp import montar_resumo


def _uma_os(**colunas) -> pd.Series:
    dados = {"Número da WO": "WO1", "Contrato*": "C1", "Status da Atividade": "pendente"}
    return preparar_ordens(pd.DataFrame([dados | colunas])).iloc[0]


@pytest.mark.parametrize(
    ("status", "baixa", "extra", "resultado"),
    [
        ("concluído", "", {}, "Executada"),
        ("não concluído", "", {}, "Não Executada"),
        ("não concluído", "Executada", {}, "Executada"),
        ("concluído", "Não Executada", {}, "Não Executada"),
        ("pendente", "Não Executada", {}, "Não Executada"),
        ("em rota", "", {}, "Pendente"),
        ("iniciado", "Pendente", {}, "Pendente"),
        ("em rota", "", {"Concluiu Atividade": "Sim"}, "Executada"),
        ("pendente", "", {"Tipo de OS": "Improdutiva"}, "Não Executada"),
        ("cancelado", "Executada", {}, "Fora da rota"),
        ("suspenso", "", {}, "Fora da rota"),
        ("pendente", "", {"Tipo de OS": "Saiu do TOA"}, "Fora da rota"),
        ("", "", {}, "Pendente"),
    ],
)
def test_classificacao(status, baixa, extra, resultado):
    linha = {"Status da Atividade": status, "_StatusBaixa": baixa} | extra
    assert classificar_resultado(pd.DataFrame([linha])).tolist() == [resultado]


def test_wo_repetida_conta_uma_vez_e_a_execucao_prevalece():
    ordens = preparar_ordens(
        pd.DataFrame(
            {
                "Número da WO": ["WO1", "WO1", "WO1"],
                "Status da Atividade": ["pendente", "não concluído", "concluído"],
                "Total": [4, 4, 4],
            }
        )
    )
    assert ordens["Status Quebra"].tolist() == ["Executada"]
    assert totais(ordens).total == 4


def test_totais_do_exemplo(ordens):
    geral = totais(ordens)
    assert ordens["Número da WO"].is_unique
    assert (geral.contratos, geral.tecnicos) == (10, 2)
    assert (geral.total, geral.executadas, geral.nao_executadas, geral.pendentes) == (12, 6, 3, 3)
    assert geral.quebra == pytest.approx(3 / 9)
    assert geral.execucao == pytest.approx(6 / 9)
    assert geral.projecao == 8


def test_base_sem_wo_nao_tem_ordens(atividades):
    assert preparar_ordens(None).empty
    assert preparar_ordens(pd.DataFrame()).empty
    assert preparar_ordens(atividades.drop(columns="Número da WO")).empty
    assert preparar_ordens(atividades.assign(**{"Número da WO": ""})).empty
    assert totais(pd.DataFrame()).quebra == 0


def test_sem_coluna_de_peso_cada_wo_vale_uma(atividades):
    assert totais(preparar_ordens(atividades.drop(columns="Total de tarefas"))).total == 10


def test_total_tem_prioridade_sobre_total_de_tarefas():
    assert _uma_os(**{"Total": 4, "Total de tarefas": 40})["_Tarefas"] == 4


def test_improdutivo_reparte_a_os_executada():
    os = _uma_os(**{"Status da Atividade": "concluído", "Total": 4, "Improdutivo": 1})
    assert os["Tarefas executadas"] == 3
    assert os["Tarefas não executadas"] == 1
    assert os["Motivo da quebra"] == MOTIVO_PARCIAL


def test_improdutivo_menor_que_total_deixa_o_resto_pendente():
    os = _uma_os(**{"_StatusBaixa": "Não Executada", "Total": 4, "Improdutivo": 1})
    assert os["Tarefas não executadas"] == 1
    assert os["Tarefas pendentes"] == 3


def test_pendente_fica_fora_da_quebra_mesmo_com_improdutivo():
    os = _uma_os(**{"Total": 3, "Improdutivo": 2})
    assert os["Tarefas não executadas"] == 0
    assert os["Tarefas pendentes"] == 3


def test_celula_vazia_nao_e_zero():
    os = _uma_os(**{"_StatusBaixa": "Não Executada", "Total": "", "Improdutivo": ""})
    assert (os["_Tarefas"], os["Tarefas não executadas"]) == (1, 1)


def test_motivo_externo_prevalece_sobre_a_baixa():
    os = _uma_os(
        **{
            "_StatusBaixa": "Não Executada",
            "_Baixa": "106 - CLIENTE AUSENTE",
            "Motivo de Fechamento Externo": "Portão trancado",
        }
    )
    assert os["Motivo da quebra"] == "Portão trancado"


def test_taxa_quebra():
    assert taxa_quebra(2, 6) == 0.25
    assert taxa_quebra(0, 0) == 0.0
    assert taxa_quebra(pd.Series([1, 0]), pd.Series([3, 0])).tolist() == [0.25, 0.0]


def test_contrato_vazio_usa_a_wo():
    assert coluna_de_contrato(pd.DataFrame({"Contrato*": [" "], "Número da WO": ["W"]})) == (
        "Número da WO"
    )
    assert coluna_de_contrato(pd.DataFrame({"Contrato*": ["C"], "Contrato": [""]})) == "Contrato*"
    # Na aba Base, "Contrato*" é um marcador para somar.
    assert coluna_de_contrato(pd.DataFrame({"Contrato*": ["1"], "Contrato": ["77"]})) == "Contrato"
    assert coluna_de_contrato(pd.DataFrame({"Contrato*": ["1", "0"]})) == "Número da WO"


@pytest.mark.parametrize(
    ("tipo", "pme", "gpon", "segmento"),
    [
        ("Novos Domicílios", "Sim", "Sim", "PME"),
        ("Novos Domicílios", "Não", "Sim", "Novos Domicílios"),
        ("Mudança de Pacote", "Não", "Sim", "Migração"),
        ("Mudança de Pacote", "Não", "Não", "Outros"),
        ("Instalação", "Sim", "Sim", "Outros"),
    ],
)
def test_segmento_pelos_campos_explicitos(tipo, pme, gpon, segmento):
    # Os_Migração e Segmento são legados e não reclassificam.
    legado = {"Os_Migração": "VERDADEIRO", "Segmento": "PME"}
    os = _uma_os(**{"Tipo de Atividade.1": tipo, "PME": pme, "GPON": gpon} | legado)
    assert os["_Segmento"] == segmento


def test_segmento_no_csv_operacional():
    conteudo = (
        "Contrato*;Tipo Atividade;GPON;PME;Total;Status.2\n"
        "C1;Mudança de Pacote;Sim;Não;2;pendente\n"
        "C2;Novos Domicílios;Sim;Sim;2;pendente\n"
    ).encode()
    ordens = preparar_ordens(load_activities(conteudo, "base.csv"))
    assert ordens["_Segmento"].tolist() == ["Migração", "PME"]


def test_novos_domicilios_soma_as_pme_sem_mudar_o_total():
    ordens = preparar_ordens(
        pd.DataFrame(
            {
                "Número da WO": ["WO1", "WO2", "WO3", "WO4"],
                "_EquipeMonitor": ["M1", "M1", "M2", "M2"],
                "Tipo de Atividade.1": [
                    "Novos Domicílios",
                    "Novos Domicílios",
                    "Mudança de Pacote",
                    "Mudança de Pacote",
                ],
                "PME": ["Sim", "Não", "Sim", "Não"],
                "GPON": ["Sim", "Sim", "Sim", "Não"],
                "Status da Atividade": ["não concluído", "concluído", "concluído", "pendente"],
                "Total": [2, 3, 4, 5],
            }
        )
    )
    resumo = resumo_segmentos(ordens).set_index("Segmento")
    assert resumo["O.S."].to_dict() == {
        "Novos Domicílios": 5,
        "PME": 2,
        "Migração": 4,
        "Outros": 5,
    }
    assert resumo.loc["Novos Domicílios", "Quebra"] == pytest.approx(2 / 5)
    assert resumo.loc["PME", "Quebra"] == 1
    # O total e a linha do monitor não contam a PME duas vezes.
    assert totais(ordens).total == 14
    matriz = matriz_executiva(ordens).set_index("Monitor")
    assert matriz.loc["M1", "O.S."] == 5
    assert matriz.loc["M1", "Novos Domicílios"] == pytest.approx(2 / 5)
    # Na fila de tratamento cada O.S. aparece uma vez.
    fila = fila_backoffice(ordens)
    assert fila["Segmento"].tolist() == ["Outros", "PME"]
    assert fila["Não executadas"].sum() == 2


def test_listagem_mostra_a_data_so_com_mais_de_um_dia(ordens):
    um_dia = ordens.assign(Data="09/12/2026", **{"Início": "2026-12-09 08:30:00"})
    lista = listar_ordens(um_dia)
    assert "Data" not in lista.columns
    assert lista["Início"].iloc[0] == "08:30"
    dois_dias = um_dia.assign(Data=["09/12/2026"] * 5 + ["10/12/2026"] * 5)
    assert "Data" in listar_ordens(dois_dias).columns


def test_todas_as_telas_mostram_os_mesmos_numeros():
    """Regressão do item 4: O.S. com Improdutivo menor que Total."""
    ordens = preparar_ordens(
        pd.DataFrame(
            {
                "Número da WO": ["WO1", "WO2", "WO3", "WO3", "WO4", "WO5"],
                "Recurso": ["ANA", "ANA", "BIA", "BIA", "BIA", "ANA"],
                "_EquipeMonitor": ["M1", "M1", "M2", "M2", "M2", "M1"],
                "Status da Atividade": [
                    "concluído",
                    "não concluído",
                    "concluído",
                    "concluído",
                    "pendente",
                    "cancelado",
                ],
                "Total": [4, 4, 4, 4, 3, 9],
                "Improdutivo": [1, 1, 0, 0, 2, 9],
            }
        )
    )
    geral = totais(ordens)
    assert (geral.total, geral.executadas, geral.nao_executadas, geral.pendentes) == (15, 7, 2, 6)

    resumo = montar_resumo(ordens, "09/12/2026")
    assert resumo.totais == geral
    assert matriz_executiva(ordens)["Quebra geral"].iloc[-1] == pytest.approx(2 / 9)
    assert tabela_equipes(ordens)["Quebra"].iloc[-1] == pytest.approx(2 / 9)
    for tabela in (
        tabela_equipes(ordens).iloc[:-1],
        tabela_tecnicos(ordens),
        resumo_segmentos(ordens),
        ranking(ordens, "Cidade"),
        somar_por(ordens, "Monitor", "Técnico"),
    ):
        assert tabela["O.S."].sum() == 15
        assert tabela["Não executadas"].sum() == 2
    assert motivos(ordens)["Não executadas"].sum() == 2

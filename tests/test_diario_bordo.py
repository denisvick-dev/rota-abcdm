"""Diário de Bordo: leitura, gravação por célula e criação das abas."""

from __future__ import annotations

from datetime import date

import pytest
from planilha_falsa import AbaFalsa, PlanilhaFalsa

from services import diario_bordo as diario

ABA = "Dezembro 2026"


@pytest.fixture
def aba() -> AbaFalsa:
    return AbaFalsa(
        ABA,
        [
            ["Login", "RE", "Técnico", "Monitor", "1/dez.", "2/dez.", "", "obs"],
            ["a1", "8154.0", " Ana Silva ", "M1", "ATIVO", "", "", "nota"],
            ["", "", "", "", "", "", "", ""],
            ["b1", "8154", "Bia Souza", "M2", "ferias", "", "", ""],
            ["c1", "9000", "Caio Lima", "M2", "Desconhecido", "FALTA", "", ""],
        ],
    )


@pytest.fixture(autouse=True)
def planilha(monkeypatch, aba) -> PlanilhaFalsa:
    falsa = PlanilhaFalsa(aba)
    monkeypatch.setattr(diario, "abrir_planilha", lambda: falsa)
    diario.ler_aba.clear()
    yield falsa
    diario.ler_aba.clear()


def test_leitura_guarda_a_linha_da_planilha_e_padroniza():
    tabela = diario.carregar_planilha(ABA)
    assert tabela.index.tolist() == [2, 4, 5]  # a linha 3 está vazia
    assert tabela.loc[2, ["RE", "Técnico"]].tolist() == ["8154", "Ana Silva"]
    assert tabela["1/dez."].tolist() == ["ATIVO", "FÉRIAS", "Desconhecido"]
    assert "" not in tabela.columns


def test_ferias_licenca_e_suspensao_sao_opcoes():
    assert {"FÉRIAS", "LICENÇA", "SUSPENSÃO"} <= set(diario.STATUS)
    assert diario.padronizar_status("licenca") == "LICENÇA"


def test_grava_so_a_celula_do_tecnico_com_re_repetido(aba):
    antes = aba.get_all_values()
    tabela = diario.carregar_planilha(ABA)

    assert diario.gravar_status(ABA, tabela.loc[[4]], "2/dez.", "FOLGA") == 1

    assert aba.gravacoes == [{"range": "F4", "values": [["FOLGA"]]}]
    antes[3][5] = "FOLGA"
    assert aba.valores == antes
    # A leitura seguinte já vê o valor novo.
    assert diario.carregar_planilha(ABA).loc[4, "2/dez."] == "FOLGA"


def test_lote_preserva_o_que_outra_pessoa_lancou_no_meio_tempo(aba):
    tabela = diario.carregar_planilha(ABA)
    aba.valores[4][4] = "ATESTADO"  # outro usuário, outro dia
    assert diario.gravar_status(ABA, tabela, "2/dez.", "ATIVO") == 3
    assert [bloco["range"] for bloco in aba.gravacoes] == ["F2", "F4", "F5"]
    assert aba.valores[4][4] == "ATESTADO"


def test_nao_grava_quando_as_linhas_mudaram_de_lugar(aba):
    tabela = diario.carregar_planilha(ABA)
    aba.valores.insert(1, ["n1", "1", "Novo Técnico", "M1", "", "", "", ""])
    with pytest.raises(diario.PlanilhaAlterada):
        diario.gravar_status(ABA, tabela.loc[[4]], "2/dez.", "FALTA")
    assert aba.gravacoes == []
    # O cache foi descartado: a próxima leitura traz as linhas novas.
    assert diario.carregar_planilha(ABA).loc[5, "Técnico"] == "Bia Souza"


def test_lote_vazio_nao_grava(aba):
    assert diario.gravar_status(ABA, diario.carregar_planilha(ABA).iloc[:0], "1/dez.", "FALTA") == 0
    assert aba.gravacoes == []


def test_aba_fora_do_padrao_explica_o_que_falta():
    with pytest.raises(ValueError, match="vazia"):
        diario.montar_tabela([])
    with pytest.raises(ValueError, match="Monitor"):
        diario.montar_tabela([["RE", "Técnico"]])


def test_filtro_por_monitor_nome_sem_acento_e_re():
    tabela = diario.carregar_planilha(ABA)
    assert diario.filtrar_equipe(tabela, ["M2"], "")["Técnico"].tolist() == [
        "Bia Souza",
        "Caio Lima",
    ]
    assert len(diario.filtrar_equipe(tabela, [], "silva")) == 1
    assert len(diario.filtrar_equipe(tabela, [], "8154")) == 2


def test_resumo_conta_dias_por_status():
    resumo = diario.resumo_por_tecnico(diario.carregar_planilha(ABA)).set_index("Técnico")
    assert resumo.loc["Bia Souza", "FÉRIAS"] == 1
    assert resumo.loc["Caio Lima", "FALTA"] == 1
    assert resumo.loc["Caio Lima", "Desconhecido"] == 1


def test_periodo_atual_fica_dentro_das_abas_existentes():
    assert diario.periodo_atual(date(2026, 12, 23)) == "Dezembro 2026"
    assert diario.periodo_atual(date(2027, 5, 1)) == "Maio 2027"
    assert diario.periodo_atual(date(2026, 1, 1)) == "Dezembro 2026"
    assert diario.periodo_atual(date(2028, 1, 1)) == "Dezembro 2027"


def test_dias_do_mes_respeitam_o_calendario():
    assert len(diario.dias_do_mes(2027, 2)) == 28
    assert diario.dias_do_mes(2026, 12)[0] == "1/dez."


def test_aba_nova_nasce_com_a_equipe_e_os_dias_em_branco(planilha):
    planilha.abas.append(
        AbaFalsa("Janeiro", [["RE", "Técnico", "Monitor", "1/jan."], ["1", "Ana", "M1", "FALTA"]])
    )
    tabela = diario.carregar_ou_criar("Janeiro 2027")
    assert tabela["Técnico"].tolist() == ["Ana"]
    assert len(diario.colunas_de_dias(tabela)) == 31
    assert tabela[diario.colunas_de_dias(tabela)].eq("").all(axis=None)


def test_criar_abas_nao_mexe_nas_existentes(planilha, aba):
    planilha.abas.append(
        AbaFalsa("Janeiro", [["RE", "Técnico", "Monitor", "1/jan."], ["1", "Ana", "M1", ""]])
    )
    novas = diario.criar_abas_que_faltam()
    assert len(novas) == 12 and ABA not in novas
    assert aba.gravacoes == []
    assert diario.criar_abas_que_faltam() == []

"""Tabelas da Quebra, da Volumetria e resumo do WhatsApp."""

from __future__ import annotations

from datetime import datetime

import pandas as pd
import pytest
from matplotlib import font_manager

from services.base_diaria import BaseDiaria
from services.ordens import TOTAL_GERAL, preparar_ordens, totais
from services.quebra import (
    auditoria,
    base_classificada,
    conferir_status,
    fila_backoffice,
    matriz_executiva,
    meta_por_linha,
    motivos,
    projetar_fechamento,
    quebra_sem_cliente_ausente,
    resumo_segmentos,
)
from services.volumetria import comparar_escala, tabela_equipes, tabela_tecnicos
from services.whatsapp import (
    NEGRITO,
    NORMAL,
    TITULO,
    gerar_imagem,
    gerar_imagem_quebra,
    legenda_quebra,
    legenda_whatsapp,
    montar_resumo,
    montar_resumo_quebra,
    texto_quebra,
    texto_whatsapp,
)


def test_matriz_ordena_pela_quebra_e_fecha_com_o_total(ordens):
    matriz = matriz_executiva(ordens)
    assert matriz["Monitor"].tolist() == ["MONITOR 1", "MONITOR 2", TOTAL_GERAL]
    assert matriz["Quebra geral"].tolist() == pytest.approx([2 / 5, 1 / 4, 3 / 9])
    assert matriz["O.S."].tolist() == [6, 6, 12]
    assert matriz["Contratos"].iloc[-1] == 10
    # Segmento sem tarefa avaliada fica vazio, não 0%.
    assert matriz["PME"].isna().all()


def test_segmentos_usam_a_meta_de_cada_um(ordens):
    resumo = resumo_segmentos(ordens).set_index("Segmento")
    assert resumo.loc["Migração", "Meta"] == 0.25
    assert resumo.loc["Outros", "Meta"] == 0.20
    assert resumo.loc["PME", "O.S."] == 0
    assert meta_por_linha(pd.DataFrame({"Monitor": ["M1"]})).tolist() == [0.20]


def test_motivos_formam_o_pareto(ordens):
    pareto = motivos(ordens)
    assert pareto["Motivo"].tolist() == ["106 - Ausente", "125 - Desiste"]
    assert pareto["Não executadas"].tolist() == [2, 1]
    assert pareto["% acumulado"].iloc[-1] == pytest.approx(1)


def test_quebra_sem_cliente_ausente_so_tira_da_quebra(ordens):
    # 3 não executadas em 9 avaliadas; 2 delas com baixa 106.
    assert quebra_sem_cliente_ausente(ordens) == pytest.approx(1 / 9)
    assert pd.isna(quebra_sem_cliente_ausente(ordens.drop(columns="_Baixa")))
    assert pd.isna(quebra_sem_cliente_ausente(ordens.iloc[:0]))


def test_projecao_do_fechamento(ordens):
    tabela = projetar_fechamento(ordens, "Monitor", minimo=1).set_index("Monitor")
    monitor = tabela.loc["MONITOR 1"]
    assert monitor["Fechamento otimista"] == pytest.approx((2 + 0.15) / 6)
    assert monitor["Fechamento base"] == pytest.approx((2 + 0.30) / 6)
    # 3 executadas + 1 pendente não chegam a 80% de 6.
    assert monitor["Situação"] == "Fora de alcance"
    assert pd.isna(monitor["Execução necessária"])
    # Faltam 4,8 − 3 = 1,8 executadas entre 2 pendentes.
    assert tabela.loc["MONITOR 2", "Execução necessária"] == pytest.approx(0.9)
    assert tabela.loc["MONITOR 2", "Situação"] == "Em aberto"
    assert projetar_fechamento(ordens, "Monitor", minimo=50).empty


def test_fila_do_backoffice_pesa_quebra_em_dobro(ordens):
    fila = fila_backoffice(ordens)
    assert fila["Pontos"].tolist() == [5, 4]
    assert fila["Prioridade"].tolist() == ["Média", "Baixa"]
    assert fila_backoffice(ordens.iloc[:0]).empty


def test_auditoria_fecha_a_conta(atividades, ordens):
    base = BaseDiaria("base.csv", None, None, [], ordens, len(atividades), 0, 0)
    etapas = auditoria(base).set_index("Etapa")["Quantidade"]
    assert etapas["Linhas no recorte"] == 11
    assert etapas["Linhas repetidas da mesma WO ou sem WO"] == 1
    assert etapas["WOs analisadas"] == 10


def test_conferencia_so_existe_com_a_coluna_da_planilha(ordens):
    assert conferir_status(ordens).empty
    com_status = ordens.assign(**{"Status da O.S 1": "BAIXADA"})
    assert conferir_status(com_status)["O.S."].sum() == 9


def test_base_classificada_so_mostra_motivo_quando_ha_quebra(ordens):
    base = base_classificada(ordens)
    assert base.loc[base["Não executadas"].eq(0), "Motivo da quebra"].eq("").all()
    assert base["Contrato"].is_unique


def test_volumetria_por_equipe_e_tecnico(ordens):
    equipes = tabela_equipes(ordens)
    assert equipes["Monitor"].iloc[-1] == TOTAL_GERAL
    assert equipes["Técnicos"].tolist() == [1, 1, 2]
    assert equipes["O.S./técnico"].tolist() == [6, 6, 6]
    assert equipes["Projeção"].iloc[-1] == 8
    tecnicos = tabela_tecnicos(ordens).set_index("Técnico")
    assert tecnicos.loc["ANA", "% da meta"] == pytest.approx(3 / 7)


def test_escala_compara_montados_e_aceita_zero(ordens):
    escala = comparar_escala(totais(ordens), montados=3).set_index("Equipe")
    assert escala.loc["Escalados", "O.S./técnico"] == 6
    assert escala.loc["Montados", "O.S./técnico"] == 4
    assert comparar_escala(totais(ordens), 0).iloc[1]["% da meta"] == 0


def test_tabelas_aceitam_so_pendentes(atividades):
    pendentes = preparar_ordens(atividades.iloc[[3]])
    assert pd.isna(matriz_executiva(pendentes)["Quebra geral"].iloc[-1])
    assert pd.isna(tabela_equipes(pendentes)["Execução"].iloc[-1])
    assert motivos(pendentes).empty
    assert gerar_imagem(montar_resumo(pendentes, "")).startswith(b"\x89PNG")
    assert gerar_imagem_quebra(montar_resumo_quebra(pendentes, "")).startswith(b"\x89PNG")


def test_resumo_do_whatsapp(ordens):
    # "$" na planilha não pode virar fórmula na imagem.
    ordens = ordens.assign(**{"_EquipeMonitor": "EQUIPE $1 e $2"})
    resumo = montar_resumo(ordens, "09/12/2026", datetime(2026, 12, 9, 15, 16))
    legenda, texto = legenda_whatsapp(resumo), texto_whatsapp(resumo)
    assert texto.startswith(legenda)
    assert "*Operação ABCDM* 09/12/2026\nBase atualizada em 09/12 às 15:16" in legenda
    assert "Executadas: 6 (50,0%)" in legenda
    assert "*Quebra: 33,3% 🔴* (meta 20%)" in legenda
    assert "Quebra sem cliente ausente (106): 11,1%" in legenda
    assert "EQUIPE $1 e $2: 12 O.S. · 6 exec. · 3 não exec. · 3 pend." in texto
    assert "Mauá: 4 O.S. · 3 exec. · 0 não exec. · 1 pend. · quebra 0,0%\n" in texto
    assert "106 - Ausente: 2 (66,7%)" in texto
    assert "Por segmento" not in legenda
    assert gerar_imagem(resumo).startswith(b"\x89PNG")


def test_resumo_avisa_que_novos_domicilios_inclui_as_pme(ordens):
    aviso = "Novos Domicílios inclui as PME"
    assert aviso not in texto_whatsapp(montar_resumo(ordens, ""))
    com_pme = ordens.assign(_Segmento="PME")
    assert aviso in texto_whatsapp(montar_resumo(com_pme, ""))


def test_resumo_da_quebra_do_whatsapp(ordens):
    resumo = montar_resumo_quebra(ordens, "09/12/2026", datetime(2026, 12, 9, 15, 16))
    legenda, texto = legenda_quebra(resumo), texto_quebra(resumo)
    assert texto.startswith(legenda)
    assert "*Quebra ABCDM* 09/12/2026\nBase atualizada em 09/12 às 15:16" in legenda
    assert "Não executadas: 3 (25,0%)" in legenda
    assert "Avaliadas: 9 · Pendentes: 3" in legenda
    assert "*Quebra: 33,3% 🔴* (meta 20%)" in legenda
    assert "Quebra sem cliente ausente (106): 11,1%" in legenda
    assert "Projeção: 8 executadas no fechamento" in legenda
    assert "• Outros: 12 O.S. · 6 exec. · 3 não exec. · 3 pend. · quebra 33,3% 🔴" in texto
    assert "106 - Ausente: 2 (66,7%)" in texto
    assert "• ANA: 6 O.S. · 3 exec. · 2 não exec. · 1 pend. · quebra 40,0% 🔴" in texto
    assert "Por segmento" not in legenda
    assert gerar_imagem_quebra(resumo).startswith(b"\x89PNG")


def test_resumo_da_quebra_avisa_que_novos_domicilios_inclui_as_pme(ordens):
    aviso = "Novos Domicílios inclui as PME"
    assert aviso not in texto_quebra(montar_resumo_quebra(ordens, ""))
    com_pme = ordens.assign(_Segmento="PME")
    assert aviso in texto_quebra(montar_resumo_quebra(com_pme, ""))


@pytest.mark.parametrize("fonte", [TITULO, NEGRITO, NORMAL])
def test_imagem_usa_as_fontes_do_repositorio(fonte):
    arquivo = font_manager.findfont(fonte[0], fallback_to_default=False)
    assert "assets/fonts" in arquivo.replace("\\", "/")

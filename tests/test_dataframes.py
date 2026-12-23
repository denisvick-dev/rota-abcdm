"""Testes das regras de tratamento de dados (dataframes)."""

from __future__ import annotations

import sys
from io import BytesIO
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import Workbook

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.atividades import (  # noqa: E402
    attach_assets,
    clean_text,
    distinct_values,
    is_missing,
    is_present,
    most_frequent_type,
    prepare_dashboard_orders,  # noqa: E402
    summarize_by,
)
from services.base_diaria import (  # noqa: E402
    add_team_metadata,
    count_orders,
    entity_set,
    filter_activities,
    load_activities,
    prepare_activities,
)
from services.volumetria import volume_counts  # noqa: E402


def test_clean_text_and_missing_helpers():
    series = pd.Series(["  Ana  ", "", "nan", "None", "NULL", "<NA>", "  0  ", None])
    cleaned = clean_text(series)
    assert cleaned.tolist()[:5] == ["Ana", "", "nan", "None", "NULL"]
    assert is_missing(series).tolist() == [False, True, True, True, True, True, False, True]
    assert is_present(series).tolist() == [True, False, False, False, False, False, True, False]


def test_most_frequent_type_ignores_sentinels():
    activities = pd.DataFrame(
        {
            "Recurso": ["Ana", "Ana", "Ana", "Ana"],
            "Tipo de Atividade.1": ["nan", "Instalação", "", "Instalação"],
        }
    )
    result = most_frequent_type(activities, "Recurso")
    assert result.to_dict() == {"Ana": "Instalação"}


def test_distinct_values_ignores_sentinels():
    activities = pd.DataFrame(
        {
            "Cidade": ["Santo André", "nan", "Santo André", "São Paulo", "", "None"],
            "Recurso": ["Ana", "Bia", "Carol", "Davi", "Eva", "Fê"],
        }
    )
    result = distinct_values(activities, "Cidade", "Recurso")
    assert result["Santo André"] == 2
    assert "nan" not in result.index
    assert "" not in result.index
    assert "None" not in result.index


def test_summarize_by_ignores_sentinel_wo_and_group():
    activities = pd.DataFrame(
        {
            "Recurso": ["Ana", "Ana", "nan", ""],
            "Número da WO": ["WO1", "nan", "WO2", "WO3"],
            "Grupo de status": ["Concluída", "Pendente", "Concluída", "Pendente"],
            "Duração (min)": [10.0, 20.0, 30.0, 40.0],
        }
    )
    summary = summarize_by(activities, "Recurso", "Técnico")
    assert summary.to_dict("records") == [
        {
            "Técnico": "Ana",
            "Total": 1,
            "Concluída": 1,
            "Pendente": 0,
            "Em rota": 0,
            "Outros": 0,
            "Conclusão": 1.0,
            "Tempo médio (min)": 10.0,
            "Tempo mediano (min)": 10.0,
            "Horas em atendimento": 10.0 / 60,
            "OS com horário": 1,
        }
    ]


def test_entity_set_ignores_sentinels_and_matches_count_orders():
    frame = pd.DataFrame(
        {
            "Número da WO": ["WO1", "nan", "", "WO2", "none", "WO2"],
            "Recurso": ["Ana", "nan", "", "Bia", "null", "Bia"],
            "Contrato": ["C1", "nan", "none", "C2", "<NA>", "C2"],
        }
    )
    assert entity_set(frame, "Número da WO") == {"WO1", "WO2"}
    assert entity_set(frame, "Recurso") == {"Ana", "Bia"}
    assert entity_set(frame, "Contrato") == {"C1", "C2"}
    assert count_orders(frame) == 2
    counts = volume_counts(frame, "Contrato")
    assert counts["Técnicos"] == 2
    assert counts["Contratos"] == 2
    assert counts["Total de tarefas"] == 2


def test_prepare_activities_does_not_mutate_input_and_cleans_contract():
    original = pd.DataFrame(
        {
            "Recurso": [" Ana "],
            "Data": ["09/12/2026"],
            "Status da Atividade": [" Concluída "],
            "Endereço": [" Rua A "],
            "Cidade": [" Santo André "],
            "Início": ["08:00"],
            "Fim": ["09:00"],
            "Tipo de Atividade.1": ["Instalação"],
            "Número da WO": [" WO1 "],
            "Contrato": ["  "],
        }
    )
    snapshot = original.copy(deep=True)
    prepared = prepare_activities(original)
    assert original.equals(snapshot)
    assert prepared.data.empty
    assert prepared.removed_empty_contracts == 1
    assert prepared.contract_column == "Contrato"


def test_load_activities_strips_columns_and_autodetects_semicolon_csv():
    csv_bytes = (
        "Recurso ;Data;Status da Atividade;Endereço;Cidade;Início;Fim;Tipo de Atividade.1;Número da WO;Contrato\n"
        "Ana;09/12/2026;Concluída;Rua A;Mauá;08:00;09:00;Instalação;WO1;C1\n"
    ).encode("utf-8")
    loaded = load_activities(csv_bytes, "base.csv")
    assert "Recurso" in loaded.columns
    assert "Recurso " not in loaded.columns
    assert loaded.loc[0, "Cidade"] == "Mauá"
    assert loaded.loc[0, "Número da WO"] == "WO1"


def test_load_activities_maps_primary_activity_type_header():
    csv_bytes = (
        "Tipo de Atividade,Tipo de Atividade_2\nInstalação,Tipo secundário\n"
    ).encode("utf-8")
    loaded = load_activities(csv_bytes, "base.csv")
    assert loaded.loc[0, "Tipo de Atividade.1"] == "Instalação"
    assert loaded.loc[0, "Tipo de Atividade_2"] == "Tipo secundário"


def test_load_activities_accepts_macro_enabled_excel_extension():
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.append(["Recurso", "Data"])
    worksheet.append(["Ana", "22/12/2026"])
    contents = BytesIO()
    workbook.save(contents)

    loaded = load_activities(contents.getvalue(), "base.xlsm")

    assert loaded.loc[0, "Recurso"] == "Ana"


def test_load_activities_autodetects_comma_csv_when_sniffer_fails():
    csv_bytes = b"Recurso,Data,Status da Atividade\nAna,09/12/2026,Concluida\n"
    loaded = load_activities(csv_bytes, "base.csv")
    assert list(loaded.columns) == ["Recurso", "Data", "Status da Atividade"]
    assert loaded.loc[0, "Recurso"] == "Ana"


def test_load_activities_accepts_utf16_csv():
    csv_bytes = (
        "Recurso;Data;Status da Atividade\nAna;09/12/2026;Concluida\n"
    ).encode("utf-16")
    loaded = load_activities(csv_bytes, "base.csv")
    assert loaded.loc[0, "Recurso"] == "Ana"


def test_load_activities_recovers_csv_with_malformed_quotes():
    csv_bytes = (
        'Recurso;Data;Status da Atividade\nAna;09/12/2026;"Concluída"x\n'
    ).encode("utf-8")
    loaded = load_activities(csv_bytes, "base.csv")
    assert list(loaded.columns) == ["Recurso", "Data", "Status da Atividade"]
    assert loaded.loc[0, "Recurso"] == "Ana"


def test_filter_activities_ignores_missing_search_columns():
    df = pd.DataFrame({"Recurso": ["Ana", "Bia"], "Cidade": ["Mauá", "Santos"]})
    filtered = filter_activities(df, {}, "santos", ["Recurso", "Cidade", "Endereço"])
    assert filtered["Recurso"].tolist() == ["Bia"]


def test_prepare_dashboard_orders_dedupes_and_classifies():
    activities = pd.DataFrame(
        {
            "Número da WO": ["WO1", "WO1", "WO2", "WO3", ""],
            "Status da Atividade": ["Pendente", "Concluída", "Pendente", "Pendente", "Concluída"],
            "Tipo de OS": ["", "", "Improdutiva", "", ""],
            "Data": ["09/12/2026"] * 5,
            "Recurso": ["Ana", "Ana", "Ana", "Bia", "Bia"],
            "_StatusBaixa": ["", "Executada", "Não executada", "", ""],
            "_Baixa": ["", "001 - Concluída", "101 - Cliente ausente", "", ""],
        }
    )
    prepared = prepare_dashboard_orders(activities)
    by_wo = prepared.set_index("_DashboardWO")
    assert by_wo.loc["WO1", "_ResultadoOSError"] == "Executada"
    assert by_wo.loc["WO2", "_ResultadoOSError"] == "Improdutiva"
    assert by_wo.loc["WO3", "_ResultadoOSError"] == "Pendente"
    assert "" not in by_wo.index


def test_attach_assets_matches_by_name_and_marks_unlisted():
    summary = pd.DataFrame({"Técnico": ["ANA SILVA", "CARLOS"]})
    assets = pd.DataFrame(
        {
            "RE": ["1", "2"],
            "Login": ["z001", "z002"],
            "Técnico": ["Ana Silva", "Bia Souza"],
            "Monitor": ["M1", "M2"],
            "Base": ["Santo André", "Mauá"],
            "Situação": ["ATIVO", "ATIVO"],
        }
    )
    enriched = attach_assets(summary, assets, login_column=None)
    assert enriched.loc[0, "Monitor"] == "M1"
    assert enriched.loc[0, "Lista de ativos"] == "Na lista"
    assert enriched.loc[1, "Lista de ativos"] == "Fora da lista"
    assert enriched.loc[1, "Monitor"] == "—"


def test_attach_assets_prefers_login_when_available():
    summary = pd.DataFrame(
        {
            "Técnico": ["Nome Divergente"],
            "Login": ["z002"],
        }
    )
    assets = pd.DataFrame(
        {
            "RE": ["1", "2"],
            "Login": ["z001", "z002"],
            "Técnico": ["Ana Silva", "Bia Souza"],
            "Monitor": ["M1", "M2"],
            "Base": ["Santo André", "Mauá"],
            "Situação": ["ATIVO", "ATIVO"],
        }
    )
    enriched = attach_assets(summary, assets, login_column="Login")
    assert enriched.loc[0, "Técnico"] == "Nome Divergente"
    assert enriched.loc[0, "Monitor"] == "M2"
    assert enriched.loc[0, "Lista de ativos"] == "Na lista"


def test_baixa_label_and_status_handle_sentinels():
    from services.atividades import baixa_label, baixa_status

    mapping = {"101": ("Endereco Nao Localizado", "Não Executada")}
    assert baixa_label("", mapping) == "Não informado"
    assert baixa_label("nan", mapping) == "Não informado"
    assert baixa_label("None", mapping) == "Não informado"
    assert baixa_label("<NA>", mapping) == "Não informado"
    assert baixa_label("101", mapping) == "101 - Endereco Nao Localizado"
    assert baixa_status("", mapping) == "Não mapeado"
    assert baixa_status("nan", mapping) == "Não mapeado"
    assert baixa_status("101", mapping) == "Não Executada"


def _xlsx_bytes() -> bytes:
    from io import BytesIO

    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["Recurso", "Data", "Status da Atividade"])
    ws.append(["Ana", "09/12/2026", "Concluida"])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_load_activities_detecta_xlsx_sem_extensao():
    loaded = load_activities(_xlsx_bytes(), "Rota ABCDM")
    assert loaded.loc[0, "Recurso"] == "Ana"


def test_load_activities_detecta_xlsx_com_extensao_errada():
    loaded = load_activities(_xlsx_bytes(), "base.csv")
    assert loaded.loc[0, "Recurso"] == "Ana"


def test_load_activities_aceita_xlsm():
    loaded = load_activities(_xlsx_bytes(), "base.xlsm")
    assert loaded.loc[0, "Recurso"] == "Ana"


def test_load_activities_detecta_csv_sem_extensao():
    loaded = load_activities(b"Recurso;Data\nAna;09/12/2026\n", "Base")
    assert loaded.loc[0, "Recurso"] == "Ana"


def test_load_activities_rejeita_binario_sem_extensao():
    with pytest.raises(ValueError, match="Formato de arquivo não suportado"):
        load_activities(b"\x00\x01\x02\x03", "arquivo")


def test_load_activities_mapeia_colunas_da_aba_base():
    conteudo = (
        "Status;Improdutivo;Total;Contrato*;Tipo Atividade;GPON;Tipo de Baixa;"
        "Período;Monitor;Segmento;Status.2;Endereço Completo;Tipo Residência\n"
        "Não Executada;2;2;WO-1;Novos Domicílios;Sim;-;Manhã;"
        "MAICON APARECIDO FARIA;Instalação;concluido;"
        "RUA A, 27 - CENTRO;CASA\n"
    ).encode("utf-8")
    loaded = load_activities(conteudo, "base.csv")

    assert loaded.loc[0, "Status da Atividade"] == "concluido"
    assert loaded.loc[0, "Status da Baixa"] == "Não Executada"
    assert loaded.loc[0, "Monitor"] == "MAICON APARECIDO FARIA"
    assert "Recurso" not in loaded.columns
    assert loaded.loc[0, "Endereço"] == "RUA A, 27 - CENTRO"
    assert loaded.loc[0, "Número da WO"] == "WO-1"
    assert loaded.loc[0, "Tipo de Atividade.1"] == "Novos Domicílios"


def test_add_team_metadata_prefers_monitor_from_activity_column():
    activities = pd.DataFrame(
        {
            "Recurso": ["ANA SILVA", "BIA SOUZA"],
            "Monitor": ["MAICON APARECIDO FARIA", ""],
        }
    )
    assets = pd.DataFrame(
        {
            "RE": ["1", "2"],
            "Login": ["ana", "bia"],
            "Técnico": ["ANA SILVA", "BIA SOUZA"],
            "Monitor": ["Cadastro Ana", "Cadastro Bia"],
            "Base": ["ABCDM", "ABCDM"],
            "Situação": ["ATIVO", "ATIVO"],
        }
    )

    enriched = add_team_metadata(activities, assets)

    assert enriched["_EquipeMonitor"].tolist() == [
        "MAICON APARECIDO FARIA",
        "Cadastro Bia",
    ]


def test_baixa_status_aceita_status_literal():
    from services.atividades import baixa_status

    assert baixa_status("Executada", {}) == "Executada"
    assert baixa_status("Não Executada", {}) == "Não Executada"


def test_prepare_usa_cod_baixa_como_fonte_da_baixa():
    conteudo = (
        "Status;Contrato*;Concat.Os;Monitor;Status.2;Cód.Baixa;Tipo de Baixa\n"
        "Não Executada;WO-1;WO-1,WO-2;MAICON;concluido;101;Comercial/Cliente\n"
    ).encode("utf-8")
    loaded = load_activities(conteudo, "base.csv")
    prepared = prepare_activities(loaded)

    # WO preferencial vem de Concat.Os; baixa vem do código (101 -> Não Executada).
    assert loaded.loc[0, "Número da WO"] == "WO-1,WO-2"
    assert prepared.contract_column == "Contrato*"
    assert prepared.data.loc[loaded.index[0], "_StatusBaixa"] == "Não Executada"
    assert prepared.data.loc[loaded.index[0], "_Baixa"].startswith("101 -")


def test_load_activities_deriva_data_horario_e_cidade_da_aba_base():
    from datetime import date

    conteudo = (
        "Status;Contrato*;Concat.Os;Monitor;Status.2;Período;CEP;Fim Janela\n"
        "Executada;WO-1;WO-1;MAICON;concluido;Manhã;09010-000;12:00\n"
        "Executada;WO-2;WO-2;MAICON;concluido;Tarde I;09710-000;16:00\n"
        "Pendente;WO-3;WO-3;ANA;pendente;Tarde II;09510-000;21:00\n"
    ).encode("utf-8")
    loaded = load_activities(conteudo, "base.csv")

    hoje = date.today().strftime("%d/%m/%Y")
    assert list(loaded["Data"]) == [hoje, hoje, hoje]
    assert list(loaded["Início"]) == ["08:00", "13:00", "17:00"]
    assert list(loaded["Fim"]) == ["12:00", "16:00", "21:00"]
    assert list(loaded["Cidade"]) == [
        "Santo André",
        "São Bernardo do Campo",
        "São Caetano do Sul",
    ]


def test_volume_ponderado_por_total_e_improdutivo():
    from services.volumetria import volume_counts, volume_metrics_for

    orders = pd.DataFrame(
        {
            "_Executada": [True, False, False],
            "_Improdutiva": [False, True, False],
            "_Pendente": [False, False, True],
            "Total": [4, 2, 3],
            "Improdutivo": [1, 2, 2],
        }
    )
    metricas = volume_metrics_for(orders, technicians=2)
    assert metricas["total"] == 9
    assert metricas["unproductive"] == 3
    assert metricas["executed"] == 3
    assert metricas["pending"] == 3
    assert metricas["break_rate"] == pytest.approx(1 / 2)

    contagens = volume_counts(
        pd.DataFrame(
            {
                "Total": [4, 2],
                "Número da WO": ["A", "B"],
                "Recurso": ["Ana", "Ana"],
                "Contrato*": ["C1", "C1"],
            }
        ),
        "Contrato*",
    )
    assert contagens["Contratos"] == 1
    assert contagens["Total de tarefas"] == 6


def test_prepare_prefere_contrato_estrela_quando_ambos_existem():
    tabela = pd.DataFrame(
        {
            "Recurso": ["ANA", "BIA"],
            "Data": ["09/12/2026", "09/12/2026"],
            "Status da Atividade": ["pendente", "pendente"],
            "Endereço": ["Rua A", "Rua B"],
            "Cidade": ["Santo André", "Santo André"],
            "Início": ["08:00", "08:00"],
            "Fim": ["09:00", "09:00"],
            "Tipo de Atividade.1": ["Instalação", "Instalação"],
            "Número da WO": ["WO1", "WO2"],
            "Contrato": ["", ""],
            "Contrato*": ["C1", "C2"],
        }
    )
    prepared = prepare_activities(tabela)
    assert prepared.contract_column == "Contrato*"
    assert prepared.removed_empty_contracts == 0
    assert len(prepared.data) == 2


def test_load_activities_usa_cep_codigo_postal_para_cidade():
    conteudo = (
        "Recurso;Status da Atividade;Tipo de Atividade;CEP/Código Postal\n"
        "ANA;pendente;Instalação;09710-000\n"
    ).encode("utf-8")
    dados = load_activities(conteudo, "base.csv")
    assert list(dados["Cidade"]) == ["São Bernardo do Campo"]


def test_prepare_usa_cod_de_baixa_1_quando_falta_cod_baixa():
    tabela = pd.DataFrame(
        {
            "Recurso": ["ANA"],
            "Data": ["09/12/2026"],
            "Status da Atividade": ["concluído"],
            "Endereço": ["Rua A"],
            "Cidade": ["Santo André"],
            "Início": ["08:00"],
            "Fim": ["09:00"],
            "Tipo de Atividade.1": ["Instalação"],
            "Número da WO": ["WO1"],
            "Contrato": ["C1"],
            "Cód de Baixa 1": ["101"],
        }
    )
    prepared = prepare_activities(tabela)
    assert prepared.baixa_column == "Cód de Baixa 1"
    assert prepared.data["_StatusBaixa"].iloc[0] == "Não Executada"


def test_concluiu_atividade_sobrepoe_grupo_de_status():
    tabela = pd.DataFrame(
        {
            "Recurso": ["ANA"],
            "Data": ["09/12/2026"],
            "Status da Atividade": ["em rota"],
            "Concluiu Atividade": ["Sim"],
            "Endereço": ["Rua A"],
            "Cidade": ["Santo André"],
            "Início": ["08:00"],
            "Fim": ["09:00"],
            "Tipo de Atividade.1": ["Instalação"],
            "Número da WO": ["WO1"],
            "Contrato": ["C1"],
        }
    )
    prepared = prepare_activities(tabela)
    assert prepared.data["Grupo de status"].iloc[0] == "Concluída"

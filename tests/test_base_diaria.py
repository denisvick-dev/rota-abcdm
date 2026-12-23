"""Leitura e preparo da base diária."""

from __future__ import annotations

from datetime import date
from io import BytesIO

import pandas as pd
import pytest
from openpyxl import Workbook

from services import base_diaria
from services.atividades import (
    baixa_label,
    baixa_status,
    clean_text,
    entity_set,
    format_percent,
    is_missing,
    is_present,
)
from services.base_diaria import (
    add_team_metadata,
    filter_activities,
    load_activities,
    prepare_activities,
)


def test_clean_text_and_missing_helpers():
    series = pd.Series(["  Ana  ", "", "nan", "None", "NULL", "<NA>", "  0  ", None])
    cleaned = clean_text(series)
    assert cleaned.tolist()[:5] == ["Ana", "", "nan", "None", "NULL"]
    assert is_missing(series).tolist() == [False, True, True, True, True, True, False, True]
    assert is_present(series).tolist() == [True, False, False, False, False, False, True, False]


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
    csv_bytes = ("Tipo de Atividade,Tipo de Atividade_2\nInstalação,Tipo secundário\n").encode(
        "utf-8"
    )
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
    csv_bytes = ("Recurso;Data;Status da Atividade\nAna;09/12/2026;Concluida\n").encode("utf-16")
    loaded = load_activities(csv_bytes, "base.csv")
    assert loaded.loc[0, "Recurso"] == "Ana"


def test_load_activities_recovers_csv_with_malformed_quotes():
    csv_bytes = ('Recurso;Data;Status da Atividade\nAna;09/12/2026;"Concluída"x\n').encode("utf-8")
    loaded = load_activities(csv_bytes, "base.csv")
    assert list(loaded.columns) == ["Recurso", "Data", "Status da Atividade"]
    assert loaded.loc[0, "Recurso"] == "Ana"


def test_baixa_label_and_status_handle_sentinels():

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

    assert baixa_status("Executada", {}) == "Executada"
    assert baixa_status("Não Executada", {}) == "Não Executada"


def test_prepare_usa_cod_baixa_como_fonte_da_baixa():
    conteudo = (
        "Status;Contrato*;Concat.Os;Monitor;Status.2;Cód.Baixa;Tipo de Baixa\n"
        "Não Executada;WO-1;1 - ADESAO|43 - PONTO VIRTUA;MAICON;concluido;101;Comercial/Cliente\n"
    ).encode("utf-8")
    loaded = load_activities(conteudo, "base.csv")
    prepared = prepare_activities(loaded)

    # Concat.Os traz os tipos de O.S., não o número; a baixa vem do código (101).
    assert loaded.loc[0, "Número da WO"] == "WO-1"
    assert prepared.contract_column == "Contrato*"
    assert prepared.data.loc[loaded.index[0], "_StatusBaixa"] == "Não Executada"
    assert prepared.data.loc[loaded.index[0], "_Baixa"].startswith("101 -")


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
    assert prepared.data["_StatusBaixa"].iloc[0] == "Não Executada"


def test_entity_set_ignora_vazios():
    tabela = pd.DataFrame({"Recurso": ["Ana", "nan", "", "Bia", "null", "Bia"]})
    assert entity_set(tabela, "Recurso") == {"Ana", "Bia"}


def test_aba_base_deriva_data_horario_e_cidade(monkeypatch):
    # A data vem do relógio de Brasília, não do fuso do servidor.
    monkeypatch.setattr(base_diaria, "hoje", lambda: date(2026, 12, 9))
    conteudo = (
        "Status;Contrato*;Concat.Os;Monitor;Status.2;Período;CEP;Fim Janela\n"
        "Executada;WO-1;WO-1;MAICON;concluido;Manhã;09010-000;12:00\n"
        "Executada;WO-2;WO-2;MAICON;concluido;Tarde I;09710-000;16:00\n"
        "Pendente;WO-3;WO-3;ANA;pendente;Tarde II;09510-000;21:00\n"
    ).encode("utf-8")
    dados = load_activities(conteudo, "base.csv")

    assert set(dados["Data"]) == {"09/12/2026"}
    assert list(dados["Início"]) == ["08:00", "13:00", "17:00"]
    assert list(dados["Fim"]) == ["12:00", "16:00", "21:00"]
    assert list(dados["Cidade"]) == [
        "Santo André",
        "São Bernardo do Campo",
        "São Caetano do Sul",
    ]


@pytest.mark.parametrize(
    ("cep", "cidade"),
    [
        ("09123-000", "Santo André"),
        ("9123000", "Santo André"),  # zero à esquerda perdido no Excel
        ("09310000", "Mauá"),
        ("09400-100", "Ribeirão Pires"),
        ("09450-000", "Rio Grande da Serra"),
        ("09530-000", "São Caetano do Sul"),
        ("09890-000", "São Bernardo do Campo"),
        ("09990-000", "Diadema"),
        ("01310-100", ""),
        ("", ""),
    ],
)
def test_cidade_pelo_cep(cep, cidade):
    assert base_diaria._cidade_por_cep(cep) == cidade


def test_filtros_combinam_colunas_e_ignoram_as_ausentes():
    tabela = pd.DataFrame({"Recurso": ["Ana", "Bia", "Ana"], "Cidade": ["Mauá", "Mauá", "Diadema"]})
    assert len(filter_activities(tabela, {"Recurso": ["Ana"], "Cidade": ["Mauá"]})) == 1
    assert len(filter_activities(tabela, {})) == 3


def test_cadastro_usa_o_login_quando_o_nome_diverge():
    atividades = pd.DataFrame({"Recurso": ["Nome Divergente"], "Login do Técnico": ["z002"]})
    ativos = pd.DataFrame(
        {
            "RE": ["1", "2"],
            "Login": ["z001", "z002"],
            "Técnico": ["Ana Silva", "Bia Souza"],
            "Monitor": ["M1", "M2"],
            "Base": ["Santo André", "Mauá"],
            "Situação": ["ATIVO", "ATIVO"],
        }
    )
    assert add_team_metadata(atividades, ativos)["_EquipeMonitor"].tolist() == ["M2"]


def test_percentual_em_portugues():
    assert format_percent(0.2134) == "21,3%"
    assert format_percent(float("nan")) == "—"

"""Fixtures comuns. Nenhum teste acessa a rede nem a base salva em disco."""

from __future__ import annotations

import pandas as pd
import pytest

from services import sincronizacao
from services.ordens import preparar_ordens


@pytest.fixture(autouse=True)
def _estado_limpo(monkeypatch, tmp_path):
    monkeypatch.setattr(sincronizacao, "CACHE_FILE", tmp_path / "sem_cache.csv")
    # Sem o arquivo de configuração do repositório: cada teste diz o que quer.
    monkeypatch.setattr(sincronizacao, "CONFIG_FILE", tmp_path / "sem_config.toml")
    sincronizacao._estado.clear()
    sincronizacao._TOKEN_GRAPH.clear()
    yield
    sincronizacao._estado.clear()


@pytest.fixture
def atividades() -> pd.DataFrame:
    """Dez WOs (a WO1 repetida): 6 tarefas executadas, 3 não executadas e 3 pendentes."""
    linhas = [
        # WO, técnico, status, baixa, motivo, cidade, monitor, tarefas
        ("WO1", "ANA", "concluído", "Executada", "409 - OK", "Santo André", "MONITOR 1", 2),
        ("WO1", "ANA", "concluído", "Executada", "409 - OK", "Santo André", "MONITOR 1", 2),
        (
            "WO2",
            "ANA",
            "não concluído",
            "Não Executada",
            "106 - Ausente",
            "Diadema",
            "MONITOR 1",
            2,
        ),
        ("WO3", "ANA", "pendente", "Não mapeado", "", "Diadema", "MONITOR 1", 1),
        ("WO4", "ANA", "concluído", "Executada", "409 - OK", "Diadema", "MONITOR 1", 1),
        ("WO5", "BIA", "concluído", "Executada", "409 - OK", "Mauá", "MONITOR 2", 1),
        ("WO6", "BIA", "concluído", "Executada", "409 - OK", "Mauá", "MONITOR 2", 1),
        ("WO7", "BIA", "em rota", "Não mapeado", "", "Mauá", "MONITOR 2", 1),
        ("WO8", "BIA", "concluído", "Executada", "477 - MESH", "Mauá", "MONITOR 2", 1),
        (
            "WO9",
            "BIA",
            "não concluído",
            "Não Executada",
            "125 - Desiste",
            "Diadema",
            "MONITOR 2",
            1,
        ),
        ("WO10", "BIA", "pendente", "Não mapeado", "", "Diadema", "MONITOR 2", 1),
    ]
    colunas = [
        "Número da WO",
        "Recurso",
        "Status da Atividade",
        "_StatusBaixa",
        "_Baixa",
        "Cidade",
        "_EquipeMonitor",
        "Total de tarefas",
    ]
    return pd.DataFrame(linhas, columns=colunas)


@pytest.fixture
def ordens(atividades) -> pd.DataFrame:
    return preparar_ordens(atividades)


@pytest.fixture
def aba_base() -> pd.DataFrame:
    """Aba Base com os cabeçalhos da planilha master: colunas do TOA e calculadas juntas."""
    colunas = [
        "Recurso",
        "Data",
        "Status da Atividade",
        "Cidade",
        "Tipo de Atividade",
        "Tipo de Atividade_2",
        "Número da WO",
        "Contrato",
        "Cód de Baixa 1",
        "Status",
        "Improdutivo",
        "Total",
        "Contrato*",
        "Tipo Atividade",
        "GPON",
        "Monitor",
        "Segmento",
        "Status.2",
        "PME",
        "Cód.Baixa",
        "Concat.Os",
        "Os_Migração",
    ]
    novos, mudanca, endereco = "Novos Domicílios", "Mudança de Pacote", "Mudança de Endereço"
    linhas = [
        # WO, contrato, monitor, tipo, GPON, PME, status, baixa, improdutivo, total
        ("W1", "101", "M1", novos, "Sim", "Não", "concluído", "409", 0, 3),
        ("W2", "102", "M1", novos, "Sim", "Não", "concluído", "211", 1, 1),
        ("W3", "103", "M1", novos, "Sim", "Sim", "concluído", "106", 2, 2),
        ("W4", "104", "M2", mudanca, "Sim", "Não", "concluído", "409", 0, 3),
        ("W5", "105", "M2", mudanca, "Sim", "Não", "concluído", "106", 1, 1),
        ("W6", "106", "M2", mudanca, "Não", "Não", "concluído", "409", 0, 2),
        ("W7", "107", "M2", endereco, "Sim", "Não", "pendente", "-", 0, 4),
        ("W8", "107", "M2", endereco, "Sim", "Não", "pendente", "-", 0, 1),
    ]
    tabela = [
        (
            f"TEC {monitor}",
            "2026-12-23 00:00:00",
            status,
            "MAUA",
            "Normal",
            "Instalacao",
            wo,
            contrato,
            "" if baixa == "-" else baixa,
            "Pendente" if baixa == "-" else "Não Executada" if improdutivo else "Executada",
            improdutivo,
            total,
            1,
            tipo,
            gpon,
            monitor,
            "Instalação",
            status,
            pme,
            baixa,
            "1 - ADESAO - INSTALACAO DE ASSINATURA",
            tipo == mudanca,
        )
        for wo, contrato, monitor, tipo, gpon, pme, status, baixa, improdutivo, total in linhas
    ]
    return pd.DataFrame(tabela, columns=colunas)

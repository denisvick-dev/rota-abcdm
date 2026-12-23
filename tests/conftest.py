"""Fixtures comuns. Nenhum teste acessa a rede nem a base salva em disco."""

from __future__ import annotations

import pandas as pd
import pytest

from services import sincronizacao
from services.ordens import preparar_ordens


@pytest.fixture(autouse=True)
def _estado_limpo(monkeypatch, tmp_path):
    monkeypatch.setattr(sincronizacao, "CACHE_FILE", tmp_path / "sem_cache.csv")
    sincronizacao.estado_sincronizacao.clear()
    yield
    sincronizacao.estado_sincronizacao.clear()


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

"""Google Sheets em memória, com só o que o Diário de Bordo usa."""

from __future__ import annotations

from gspread.exceptions import WorksheetNotFound
from gspread.utils import a1_to_rowcol


class AbaFalsa:
    def __init__(self, title: str, valores: list[list[str]]) -> None:
        self.title = title
        self.valores = valores
        self.gravacoes: list[dict] = []

    def get_all_values(self) -> list[list[str]]:
        return [list(linha) for linha in self.valores]

    def batch_update(self, dados: list[dict]) -> None:
        self.gravacoes += dados
        for bloco in dados:
            linha, coluna = a1_to_rowcol(bloco["range"])
            for i, valores in enumerate(bloco["values"]):
                for j, valor in enumerate(valores):
                    self.valores[linha - 1 + i][coluna - 1 + j] = valor

    def format(self, *args) -> None: ...

    def freeze(self, **kwargs) -> None: ...


class PlanilhaFalsa:
    def __init__(self, *abas: AbaFalsa) -> None:
        self.abas = list(abas)

    def worksheet(self, nome: str) -> AbaFalsa:
        for aba in self.abas:
            if aba.title == nome:
                return aba
        raise WorksheetNotFound(nome)

    def worksheets(self) -> list[AbaFalsa]:
        return self.abas

    def add_worksheet(self, nome: str, rows: int, cols: int) -> AbaFalsa:
        aba = AbaFalsa(nome, [[""] * cols for _ in range(rows)])
        self.abas.append(aba)
        return aba

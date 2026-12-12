import io

import pandas as pd
import pytest
from openpyxl import load_workbook

from tabs import rankings


@pytest.mark.parametrize("roe", ["ROE Tri. An. (%)", "ROE Ac. An. (%)"])
def test_tabela_preserva_percentuais_zeros_e_ausencias_no_excel(roe):
    tabela = pd.DataFrame({"Instituição": ["A", "B"], "Basileia (%)": [1.0534, None],
                           "CET1 (%)": [.0127, .0], roe: [.20665, None], "Ativo Total": [100, 200]})
    dados = rankings.excel_tabela(tabela, "06/2026")
    ws = load_workbook(io.BytesIO(dados))["ranking_tabela"]
    assert ws["A2"].value == "06/2026"
    assert ws["C2"].value == 1.0534 and ws["E2"].value == .20665
    assert ws["D3"].value == 0 and ws["E3"].value is None
    assert all(ws[c].number_format == "0.00%" for c in ("C2", "D2", "E2", "D3"))
    assert "%" not in ws["F2"].number_format


def test_hover_capital_mostra_ausencia_sem_converter_zero_em_lacuna():
    capital = pd.DataFrame({"Período": ["1/2026"], "CET1 (%)": [0.0], "AT1 (%)": [float("nan")],
                            "T2 (%)": [None], "Índice de Basileia Total (%)": [26.387]})
    hover = rankings.hover_capital(capital, lambda p: "03/2026")
    assert hover.tolist() == [["03/2026", "0,00%", "N/D", "N/D", "26,39%"]]

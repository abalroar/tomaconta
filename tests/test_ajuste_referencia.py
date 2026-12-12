import pandas as pd
from openpyxl import load_workbook
import app1
from tabs import rankings


def test_referencia_capital_e_razao_no_arquivo():
    dados = pd.DataFrame({"Período": ["2/2026"], "Instituição": ["A"], "CET1 (%)": [1.270057],
                          "Índice de Basileia Total (%)": [119.51], "Diferença vs Média (%)": [1.5]})
    exportado = rankings.dados_capital_excel(dados)
    arquivo = app1._gerar_excel_rankings_capital_dados_puros(
        df_export=exportado, periodos_ref=["2/2026"], bancos_referencia=["A"], df_source=dados)
    aba = load_workbook(arquivo)["indice_basileia"]
    linha = dict(zip([cel.value for cel in aba[1]], aba[2]))
    assert linha["Referência comparativa (%)"].value == .105
    assert linha["CET1 (%)"].value == .01270057
    assert "%" in linha["CET1 (%)"].number_format
    assert linha["Diferença vs Média (p.p.)"].value == 1.5

from openpyxl import load_workbook
import pandas as pd
import app1


def test_excel_preserva_precisao_de_taxas_multiplos_e_ausencia():
    dados = pd.DataFrame([{"Período": "4/2025", "LabelPeriodo": "Dez/25", "Ano": 2025,
                           "ROE Ac. Anualizado (%)": .10234, "Carteira de Crédito Bruta / PL": 5.01}])
    visual = app1._evolucao_tabela(dados)[2]
    visual.loc[0, "Dez/25"] += "*"
    livro = app1._gerar_excel_evolucao_tabela_visual(visual, ["Dez/25"], "Banco", "4/2025", "4/2025", dados)
    aba = load_workbook(livro)["evolucao_visual"]
    assert aba["B4"].value == .10234
    assert "%" in aba["B4"].number_format and "*" in aba["B4"].number_format
    assert aba["B5"].value == 5.01
    assert "x" in aba["B5"].number_format
    assert aba["B6"].value is None
    assert visual.loc[2, "Dez/25"] == "N/D"

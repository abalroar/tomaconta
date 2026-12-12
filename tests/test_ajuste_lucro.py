import app1
import pandas as pd


def test_nao_soma_semestres_de_codigos_distintos():
    df = pd.DataFrame({"Instituição": ["LISTO"] * 2, "CodInst": ["A", "B"],
                       "Período": ["2/2026", "3/2026"], "Lucro Líquido Acumulado YTD": [20, 10]})
    resultado = app1._normalizar_lucro_liquido(df)
    assert pd.isna(resultado.iloc[1]["Lucro Líquido Acumulado YTD"])
    assert resultado.iloc[1]["Lucro Líquido Trimestral"] == 10

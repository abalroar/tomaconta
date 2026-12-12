import pandas as pd
import app1


def test_delta_nao_escolhe_por_magnitude_quando_valores_conflitam():
    df = pd.DataFrame({"Instituição": ["A", "A", "B", "B"], "PL": [2., 3., 0., 0.]})
    assert pd.isna(app1._selecionar_valor_delta(df, "A", "PL"))
    assert app1._selecionar_valor_delta(df, "B", "PL") == 0

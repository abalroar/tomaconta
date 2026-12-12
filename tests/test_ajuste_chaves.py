import pandas as pd
import app1


def test_revisao_de_mesma_dimensao_invalida_valor():
    df = pd.DataFrame({"Instituição": ["A"], "Período": ["2/2026"], "PL": [100.]})
    assert app1._obter_valor_peers(df, "A", "2/2026", "PL") == 100
    df.loc[0, "PL"] = 120.
    assert app1._obter_valor_peers(df, "A", "2/2026", "PL") == 120

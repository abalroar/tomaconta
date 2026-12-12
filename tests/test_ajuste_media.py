import pandas as pd
import app1


def test_media_nao_imputa_zero_nem_abandona_ponderador():
    df = pd.DataFrame({"taxa": [None, 0.0, 0.2], "peso": [1, 0, None]})
    assert pd.isna(app1.calcular_media_ponderada(df.iloc[:1], "taxa"))
    assert pd.isna(app1.calcular_media_ponderada(df, "taxa", "peso"))
    assert pd.isna(app1.calcular_media_ponderada(df, "taxa", "ausente"))
    assert app1.calcular_media_ponderada(df.iloc[:2], "taxa") == 0
    assert app1.formatar_valor(0, "Índice de Basileia") == "0,00%"
    assert app1.formatar_valor(None, "Índice de Basileia") == "N/D"

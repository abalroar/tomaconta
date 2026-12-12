import pandas as pd
import app1


def test_carteira_generica_nao_substitui_saldo_bruto(monkeypatch):
    monkeypatch.setattr(app1, "canonicalize_institution_dataframe", lambda df, **_: df.copy())
    monkeypatch.setattr(app1, "build_institution_to_conglomerate_map", lambda *_: {})
    df = pd.DataFrame({"Instituição": ["A", "B"], "Carteira de Crédito": [130, 25],
                       "Carteira de Crédito Bruta": [None, 30]})
    ranking = app1._normalizar_indicadores_rankings(df)
    assert pd.isna(ranking.loc[0, "Carteira de Crédito Bruta"])
    assert ranking.loc[1, "Carteira de Crédito Bruta"] == 30
    assert app1._prefer_carteira_bruta(df.columns) == "Carteira de Crédito Bruta"

import app1
import pandas as pd


def test_ranking_prioriza_basileia_do_capital_na_mesma_data(monkeypatch):
    dados = pd.DataFrame({"Período": ["1/2026"], "Instituição": ["SUMUP"], "Índice de Basileia Total (%)": [.2551]})
    capital = dados.copy()
    capital["Índice de Basileia Total (%)"] = .2639
    monkeypatch.setattr(app1, "_get_rankings_capital_slice", lambda *_: capital)
    monkeypatch.setattr(app1, "canonicalize_institution_dataframe", lambda df, **_: df.copy())
    monkeypatch.setattr(app1, "build_institution_to_conglomerate_map", lambda *_: {})
    assert app1._merge_rankings_capital(dados, "", ())["Índice de Basileia Total (%)"].item() == .2639

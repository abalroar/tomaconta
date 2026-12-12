import app1
import pandas as pd


def test_periodos_vazios_aceitos(monkeypatch):
    monkeypatch.setattr(app1, "_carregar_dados_periodos_preparados", lambda *_: {"1/2026": pd.DataFrame()})
    assert app1._get_analise_base_df("vazio", (), False).empty

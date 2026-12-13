"""Revisões das três fontes que alimentam as tabelas preparadas."""
from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd
import pytest

import app1
from utils.ifdata_cache.base import CacheResult


@pytest.fixture
def sources(monkeypatch):
    base = {"Período": ["1/2026"], "Instituição": ["BANCO A"]}
    frames = {
        "principal": pd.DataFrame({**base, "Patrimônio Líquido": [100.], "Lucro Líquido Acumulado YTD": [5.],
                                   "ROE Ac. Anualizado (%)": [-1.]}),
        "ativo": pd.DataFrame({**base, **{f"Valor Contábil Bruto ({k}1)": [10.] for k in "efgh"}}),
        "passivo": pd.DataFrame({**base, "Captações (e)": [100.], "Instrumentos de Dívida Elegíveis a Capital (h)": [5.]}),
    }
    versions = {name: f"{name}-v1" for name in frames}
    load = Mock(side_effect=lambda: {"1/2026": frames["principal"].copy()})
    manager = SimpleNamespace(get_cache=lambda _: SimpleNamespace(carregar_formato_antigo=load),
                              carregar=lambda name: CacheResult(True, "", frames[name]))
    monkeypatch.setattr(app1.st, "session_state", {})
    monkeypatch.setattr(app1, "_cache_file_token", versions.__getitem__)
    monkeypatch.setattr(app1, "get_cache_manager", lambda: manager)
    app1._carregar_dados_periodos_preparados.clear()
    app1._get_rankings_direct_df.clear()
    yield frames, versions, load
    app1._carregar_dados_periodos_preparados.clear()
    app1._get_rankings_direct_df.clear()


@pytest.mark.parametrize("source,column,expected", [
    ("ativo", "Carteira de Crédito Bruta", 50.),
    ("passivo", "Core Funding", 115.),
    ("principal", "Patrimônio Líquido", 110.),
])
def test_session_and_resource_follow_each_input(sources, source, column, expected):
    frames, versions, load = sources
    app1.carregar_dados_periodos()
    app1.carregar_dados_periodos()
    assert load.call_count == 1
    frames[source].iloc[0, 2] += 10.
    versions[source] += "-new"
    app1.carregar_dados_periodos()
    assert app1.st.session_state["dados_periodos"]["1/2026"][column].item() == expected
    assert load.call_count == 2


def test_rankings_prepared_updates_when_only_passivo_changes(sources):
    frames, versions, _ = sources

    def funding():
        token = app1._cache_version_token_principal_preparado()
        return app1._get_rankings_direct_df(token, ())["Core Funding*"].item()

    assert funding() == 105.
    frames["passivo"].iloc[0, 2] += 50.
    versions["passivo"] += "-new"
    assert funding() == 155.


def test_manual_reload_runs_full_pipeline_and_invalidates_rankings(sources):
    frames, _, load = sources
    app1.carregar_dados_periodos()
    before = app1._cache_version_token_principal_preparado()
    assert app1._get_rankings_direct_df(before, ())["Core Funding"].item() == 105.
    frames["passivo"].iloc[0, 2] = 200.
    assert app1.forcar_recarregar_cache()
    refreshed = app1.st.session_state["dados_periodos"]["1/2026"]
    assert refreshed["Carteira de Crédito Bruta"].item() == 40.
    assert refreshed["Core Funding"].item() == 205.
    assert refreshed["ROE Ac. Anualizado (%)"].item() != -1.
    after = app1._cache_version_token_principal_preparado()
    assert app1._get_rankings_direct_df(after, ())["Core Funding"].item() == 205.
    app1.carregar_dados_periodos()
    assert load.call_count == 2

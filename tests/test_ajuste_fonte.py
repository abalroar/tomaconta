import app1
import pytest


def test_origem_incorreta_nao_consulta_base_analitica(monkeypatch):
    monkeypatch.setattr(app1, "_get_rankings_analytical_df", lambda *args, **kwargs: "incorreta")
    with pytest.raises(ValueError, match="inexistente"):
        app1._get_rankings_source_df("teste", "", (), "inexistente")

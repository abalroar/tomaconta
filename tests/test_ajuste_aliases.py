import app1
import pytest


def test_recarregar_sem_busca_de_alias_inativo(monkeypatch):
    monkeypatch.setattr(app1.st, "session_state", {"dict_aliases": {"a": "b"}})
    monkeypatch.setattr(app1, "carregar_cache", lambda: {"1/2026": 1})
    monkeypatch.setattr(app1, "recalcular_metricas_derivadas", lambda x: x)
    monkeypatch.setattr(app1, "construir_mapa_codinst", lambda *_: pytest.fail("coleta descartada"))
    assert app1.forcar_recarregar_cache()

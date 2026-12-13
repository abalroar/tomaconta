from unittest.mock import Mock

import app1
import pytest


def test_recarregar_sem_busca_de_alias_inativo(monkeypatch):
    monkeypatch.setattr(app1.st, "session_state", {"dict_aliases": {"a": "b"}})
    prepared = Mock(return_value={"1/2026": 1})
    monkeypatch.setattr(app1, "_carregar_dados_periodos_preparados", prepared)
    monkeypatch.setattr(app1, "_cache_file_token", lambda kind: kind)
    monkeypatch.setattr(app1, "construir_mapa_codinst", lambda *_: pytest.fail("coleta descartada"))
    assert app1.forcar_recarregar_cache()
    prepared.clear.assert_called_once_with()

from types import SimpleNamespace
import app1
import pytest


def test_perfil_opcional_nao_bloqueia_renderizacao(monkeypatch):
    estado = {}
    perfil = SimpleNamespace(confidence="low", is_mobile=False, as_dict=lambda: {})
    monkeypatch.setattr(app1.st, "session_state", estado)
    monkeypatch.setattr(app1.st, "stop", lambda: pytest.fail("renderização interrompida"))
    monkeypatch.setattr(app1, "_menu_query_param_inicial", lambda: None)
    monkeypatch.setattr(app1, "detect_device_from_headers", lambda _: perfil)
    monkeypatch.setattr(app1, "_browser_device_profile", lambda: None)
    app1._aplicar_navegacao_inicial_mobile()
    assert not estado.get("_mobile_snapshot_autoroute_done")
    monkeypatch.setattr(app1, "_browser_device_profile", lambda: {"is_mobile": True})
    app1._aplicar_navegacao_inicial_mobile()
    assert estado["menu_atual"] == "Snapshot"

from types import SimpleNamespace
import app1
import utils.ifdata_cache.official_store as store


def test_diagnostico_de_manifesto_incompleto(tmp_path, monkeypatch):
    snapshot = SimpleNamespace(root=tmp_path, revision_id="r1", manifest={"files": {}})
    cache = SimpleNamespace(get_info=lambda: {"existe": True}, coherent_read_paths=lambda: (tmp_path / "inexistente", None))
    manager = SimpleNamespace(listar_caches=lambda: ["capital"], get_cache=lambda _: cache)
    monkeypatch.setattr(store, "get_official_read_snapshot", lambda: snapshot)
    monkeypatch.setattr(app1, "get_cache_manager", lambda: manager)
    resultado = app1._manifest_official_cache()
    assert not resultado["caches"]
    assert "capital" in resultado["erros"]

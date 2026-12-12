from types import SimpleNamespace
import app1


def test_materializacao_nao_sobrescreve_metadados_atomicos(tmp_path, monkeypatch):
    arquivo = tmp_path / "meta.json"
    arquivo.write_text('{"revision":"v2"}')
    cache = SimpleNamespace(arquivo_metadata=arquivo)
    sucesso = SimpleNamespace(sucesso=True, dados=1)
    manager = SimpleNamespace(get_cache=lambda *_: cache, carregar=lambda *_: sucesso)
    monkeypatch.setattr(app1, "get_cache_manager", lambda: manager)
    monkeypatch.setattr(app1, "_get_cache_data_mtime", lambda *_: None)
    monkeypatch.setattr(app1, "_load_cache_metadata", lambda *_: {"revision": "v1"})
    monkeypatch.setattr(app1, "materialize_derived_metrics_cache", lambda **_: sucesso)
    _, erro, _ = app1.ensure_derived_metrics_cache()
    assert not erro
    assert arquivo.read_text() == '{"revision":"v2"}'

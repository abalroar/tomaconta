from types import SimpleNamespace
import app1


def test_cache_respeita_diretorio_do_gerenciador(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    manager = SimpleNamespace(base_dir=tmp_path / "base", get_cache=lambda _: None, registrar=lambda cache: None)
    assert app1._get_sgs_credit_cache(manager).base_dir == manager.base_dir

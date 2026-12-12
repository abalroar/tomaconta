from types import SimpleNamespace
import app1
import utils.individual_release_cache as published


def test_nova_tentativa_apos_falha(monkeypatch):
    monkeypatch.setattr(app1.st, "session_state", {})
    tentativas = []
    def manifesto(*_):
        tentativas.append(1)
        if len(tentativas) == 1:
            raise OSError("transitório")
        return {"caches": {"bloprudencial": {"sha256": "abc"}}}
    monkeypatch.setattr(app1, "_carregar_manifest_release_cache", manifesto)
    monkeypatch.setattr(published, "ensure_published_bloprudencial", lambda *_: False)
    for _ in range(3):
        app1._sincronizar_bloprudencial_publicado(SimpleNamespace(get_cache=lambda _: object()))
    assert len(tentativas) == 2

import app1
from types import SimpleNamespace


def test_cadastro_inacessivel_tenta_api_com_aviso(tmp_path, monkeypatch):
    monkeypatch.setattr(app1, "APP_DIR", tmp_path)
    (tmp_path / "conglomerados.csv").mkdir()
    avisos = []
    monkeypatch.setattr(app1.st, "warning", avisos.append)
    resposta = SimpleNamespace(status_code=200, text='[{"codigo": 1}]', raise_for_status=lambda: None)
    monkeypatch.setattr(app1.requests, "request", lambda *args, **kwargs: resposta)
    app1.carregar_conglomerados.clear()
    try:
        assert app1.carregar_conglomerados()[0]["codigo"] == 1
        assert "conglomerados.csv" in avisos[0]
    finally:
        app1.carregar_conglomerados.clear()

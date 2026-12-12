import logging
from types import SimpleNamespace
import app1
import utils.ifdata_cache as caches


def test_reserva_cosif_registra_o_mes_que_falhou(monkeypatch, caplog):
    def carregar(**kwargs):
        raise OSError("formato inválido")
    monkeypatch.setattr(caches, "load_bloprudencial_df_cached", carregar)
    monkeypatch.setattr(app1, "get_cache_manager", lambda: SimpleNamespace(base_dir=app1.APP_DIR))
    app1._carregar_bloprudencial_fallback_periodos.clear()
    try:
        with caplog.at_level(logging.WARNING):
            assert app1._carregar_bloprudencial_fallback_periodos(("202509",)).empty
        assert "202509" in caplog.text and "formato inválido" in caplog.text
    finally:
        app1._carregar_bloprudencial_fallback_periodos.clear()

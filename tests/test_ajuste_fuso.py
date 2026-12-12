from datetime import datetime
import pandas as pd
import app1


def test_excel_de_orgaos_usa_data_de_sao_paulo(monkeypatch):
    class Relogio:
        @staticmethod
        def now(tz=None):
            assert str(tz) == "America/Sao_Paulo"
            return datetime(2026, 6, 30)
    monkeypatch.setattr(app1, "datetime", Relogio)
    assert app1.gerar_excel_orgaos_estatutarios(pd.DataFrame({"Nome": ["A"], "Cargo": ["B"]}), "Cadastro")

from types import SimpleNamespace
import pandas as pd
import pytest
import app1


@pytest.mark.parametrize("parquet", [False, True])
def test_data_base_trimestral_e_data_br_no_mes_certo(tmp_path, monkeypatch, parquet):
    df = pd.DataFrame({"DATA_BASE": ["31/03/2026", "202601", "20260331", "20260399"], "SALDO": [1, 2, 3, 4]})
    arquivo = tmp_path / "base.parquet"
    if parquet:
        df.to_parquet(arquivo)
    manager = SimpleNamespace(get_cache=lambda _: SimpleNamespace(arquivo_dados=arquivo),
                              carregar=lambda _: SimpleNamespace(sucesso=True, dados=df))
    monkeypatch.setattr(app1, "get_cache_manager", lambda: manager)
    assert list(app1._carregar_cache_relatorio_slice("bloprudencial", str(arquivo), ("1/2026",)).SALDO) == [1, 3]

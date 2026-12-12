import pandas as pd
import pytest
from utils.ifdata_cache.critical_screens import _build_bloprud_lookup
from utils.periodos import referencia


@pytest.mark.parametrize("data", [202503.0, "202503.0", 20250331.0])
def test_chave_numerica_integral_preservada_na_consulta_4060(data):
    df = pd.DataFrame({"DATA_BASE": [data], "CONTA": ["3313000000"], "DOCUMENTO": [4060],
                       "SALDO": [123.], "NOME_CONGL": ["A"]})
    assert referencia(data) == "202503"
    assert list(_build_bloprud_lookup(df, {})) == [("202503", "A", "3313000000")]
    assert not referencia("202503.3")

def test_recorte_em_lotes_respeita_ano_mes_e_dia_do_fechamento(tmp_path):
    from types import SimpleNamespace
    from utils.ifdata_cache.bloprudencial_cache import load_bloprudencial_parquet_slice
    arquivo = tmp_path / "contas.parquet"
    df = pd.DataFrame({"DATA_BASE": ["31/03/2025", "20250332", "202503.0", "202509"], "SALDO": [1, 2, 3, 4]})
    df.to_parquet(arquivo)
    fatia = load_bloprudencial_parquet_slice(SimpleNamespace(arquivo_dados=arquivo),
                                            periodos_yyyymm=["202503"], batch_size=2)
    assert list(fatia.SALDO) == [1, 3]

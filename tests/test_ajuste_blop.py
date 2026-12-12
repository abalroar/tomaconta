import pandas as pd
from utils.ifdata_cache import critical_screens as critical


def test_consulta_4060_nao_usa_4066_sozinho_e_entende_data_br():
    base = pd.DataFrame({"NOME_CONGL": ["A", "A"], "DOCUMENTO": [4060, 4066],
                         "CONTA": ["3313000000"] * 2, "SALDO": [1, 2],
                         "DATA_BASE": ["31/03/2026", "202606"]})
    assert not critical._build_bloprud_lookup(base.iloc[1:], {})
    assert not critical._collect_bloprud_period_status(base.iloc[1:])
    assert list(critical._build_bloprud_lookup(base, {}).keys())[0][0] == "202603"
    assert set(critical._collect_bloprud_period_status(base)) == {"202603"}

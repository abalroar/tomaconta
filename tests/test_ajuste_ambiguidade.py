import app1
import pandas as pd


def test_mesmo_nome_com_dois_codigos_no_mes_nao_informa_estagio_arbitrario():
    df = pd.DataFrame({"NOME_CONGL": ["ALFA", "ALFA"], "DOCUMENTO": [4060, 4060],
                       "COD_CONGL": ["C1", "C2"], "CONTA": ["3313000000"] * 2,
                       "SALDO": [1, 2], "DATA_BASE": ["202606", "202606"]})
    resultado = app1._preparar_metricas_extra_peers(["ALFA"], ["2/2026"], None, None, None, None, None,
                                                    cache_bloprudencial=df)
    assert pd.isna(resultado["Ativos Estágio 3"][("ALFA", "2/2026")])

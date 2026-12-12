import app1
import pandas as pd


def test_ano_desconhecido_nao_escolhe_layout_antigo():
    quadro = pd.DataFrame({"ano": [None, 2024], "mes": [3, 3]})
    saida = app1._resolve_dre_entry_values_period_aware(
        quadro, {"sources_old": ["x"]}, {"x": pd.Series([42., 43.])}, {"x": "x"})
    assert pd.isna(saida[0])
    assert saida[1] == 43

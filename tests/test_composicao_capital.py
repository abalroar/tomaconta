import pandas as pd
import pytest
import app1


def test_capital_sem_parcelas_usa_pr_ou_indice():
    df = pd.DataFrame({"Período": ["2/2026"] * 3, "Instituição": ["A", "B", "C"],
                       "Capital Principal": [10., 10., 10.], "RWA Total": [100.] * 3,
                       "Índice de Basileia Capital": [1.18, None, None],
                       "Patrimônio de Referência": [None, 14., None]})
    resultado = app1._calcular_componentes_capital_rankings_df(df)
    assert resultado["Capital Complementar"].isna().all()
    assert resultado["Capital Nível II"].isna().all()
    basileia = resultado["Índice de Basileia Total (%)"]
    assert basileia.iloc[:2].tolist() == pytest.approx([1.18, .14])
    assert pd.isna(basileia.iloc[2])
    mem = app1._build_memoria_calculo_basileia_rankings(resultado, ["A", "B"], ["2/2026"])
    assert mem.loc[mem.ordem.isin([2, 3]), "valor"].isna().all()
    assert mem.loc[mem.ordem == 6, "valor"].tolist() == pytest.approx([1.18, .14])

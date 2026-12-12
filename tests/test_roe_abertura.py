import pandas as pd
import pytest

import app1


def test_abertura_exige_dezembro_imediatamente_anterior_e_mesmo_banco():
    df = pd.DataFrame({
        "Instituição": ["A", "B", "A", "A"],
        "Período": ["4/2022", "4/2023", "4/2024", "03/2025"],
        "Lucro Líquido Acumulado YTD": [10, 10, 20, 25],
        "Lucro Líquido Trimestral": [10, 10, 20, 25],
        "Patrimônio Líquido": [100, 500, 300, 400],
    })
    roe = "ROE Ac. Anualizado (%)"
    evolucao = app1._calcular_roe_alinhado_peers_para_instituicao(df, "A").set_index("Ano")
    assert pd.isna(evolucao.loc[2024, roe])
    assert evolucao.loc[2025, "Tri"] == 1
    assert evolucao.loc[2025, roe] == pytest.approx(100 / 350)
    assert app1._recalcular_roe_anualizado_df(df).loc[3, roe] == pytest.approx(100 / 350)
    tri = app1._recalcular_roe_trimestral_df(df)
    assert tri.loc[3, "ROE trimestral anualizado (%)"] == pytest.approx(100 / 350)
    for memoria in (app1._build_memoria_calculo_roe_rankings, app1._build_memoria_calculo_roe_ac_rankings):
        dados = memoria(df, ["A"], ["03/2025"])
        assert dados.loc[dados.ordem == 5, "valor"].item() == 300
        assert dados.loc[dados.ordem == 7, "valor"].item() == pytest.approx(100 / 350)

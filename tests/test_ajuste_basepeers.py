import pandas as pd
import app1


def test_carteira_pl_em_peers_exige_saldo_bruto_para_a_base_de_comparacao():
    df = pd.DataFrame({"Instituição": ["A", "A"], "Período": ["1/2025", "1/2026"],
                       "Carteira de Crédito": [500, 200], "Patrimônio Líquido": [100, 100]})
    posicao = ("Carteira de Crédito* / PL", "A", "1/2026")
    extras = {"Carteira de Crédito Bruta": {("A", "1/2026"): 300}}
    valores, _, _, flags, *_ = app1._montar_tabela_peers(
        df, ["A"], ["1/2026"], extra_values_precomputed=extras, allow_capital_fallback=False)
    assert valores[posicao] == 3
    assert flags[posicao] is None

import app1


def test_reversao_preserva_sinal_na_memoria_de_custo():
    linha = {"Trace::Custo de Crédito::PDD Crédito Anualizada": 2,
             "Trace::Custo de Crédito::PDD Crédito YTD": 1,
             "Trace::Custo de Crédito::Receita de Crédito YTD": 5,
             "Carteira de Crédito Bruta": 100}
    assert app1._calcular_metrica_extra_curada_peers("Custo de Crédito (%)", linha) == -.02
    assert app1._calcular_metrica_extra_curada_peers("Custo de Crédito / Receita de Crédito (%)", linha) == -.2

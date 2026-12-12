import pandas as pd
from tabs import rankings


def test_ordem_inclui_banco_que_so_tem_historico():
    dados = pd.DataFrame({"Instituição": ["B", "A", "C", "B"], "Período": ["1", "2", "2", "1"],
                          "taxa": [.1, .2, .4, .1]})
    ordenada = rankings.ordenar_comparacao(dados, "2", "taxa", False)
    tabela = rankings.tabela_indicador(ordenada, "taxa", ["2", "1"])
    assert list(tabela.index) == ["C", "A", "B"]
    assert tabela.at["B", "1"] == .1
    assert pd.isna(tabela.at["B", "2"])

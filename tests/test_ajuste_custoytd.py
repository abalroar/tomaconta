from utils.peers_table_model import BY_KEY, delta


def test_custos_acumulados_comparam_mesma_janela():
    for chave in ("Custo de Crédito (%)", "Custo de Crédito / Receita de Crédito (%)"):
        assert delta(.026, .02, BY_KEY[chave], "quarter") == (None, "YTD: janelas diferentes")
        assert delta(.026, .02, BY_KEY[chave], "year") == ("up", "↑ +0,60 p.p.")

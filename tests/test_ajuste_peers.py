from utils.peers_table_model import BY_KEY, delta


def test_roe_acumulado_rejeita_janelas_desiguais():
    roe = BY_KEY["ROE Acumulado YTD (%)"]
    assert delta(.2112, .2126, roe, "quarter") == (None, "YTD: janelas diferentes")
    assert delta(.2112, .2126, roe, "year") == ("down", "↓ −0,14 p.p.")

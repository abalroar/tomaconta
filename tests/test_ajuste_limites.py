from tabs.cockpit import trend


def test_mudanca_de_unidade_mantem_limites_de_relevancia():
    sinais = {"CET1": ("attention", "−0,25 p.p."), "Índice de Basileia": ("attention", "−0,26 p.p."),
              "Cobertura dos vencidos >90 dias": ("favorable", "+4,99 p.p.")}
    assert trend(sinais)["state"] == "down"
    sinais["Cobertura dos vencidos >90 dias"] = ("favorable", "+5,00 p.p.")
    assert trend(sinais)["state"] == "flat"

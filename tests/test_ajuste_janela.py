import app1


def test_janela_ytd_independe_do_rotulo_da_comparacao():
    cfg = {"comparison_basis": "ytd", "serie": {"1/2026": 10, "4/2025": 30, "1/2025": 9}}
    assert not app1._snapshot_card_delta(cfg, "1/2026", "4/2025", "Trimestre anterior")["valido"]
    assert app1._snapshot_card_delta(cfg, "1/2026", "1/2025", "Anterior")["valido"]

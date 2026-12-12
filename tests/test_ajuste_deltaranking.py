import pytest
from tabs import rankings


def test_barras_de_deltas_usam_mesmos_pontos_da_memoria():
    valor, texto = rankings.delta_taxa(.0225, .0218)
    assert valor == pytest.approx(.07)
    assert texto == "+0,07 p.p."
    assert rankings.delta_taxa(1.20, 1.15)[0] == pytest.approx(5)
    assert rankings.delta_taxa(.20, .20)[0] == 0

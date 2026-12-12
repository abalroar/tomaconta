import app1
import numpy as np
import pytest


@pytest.mark.parametrize("valor", [None, np.nan])
def test_detalhes_das_metricas_preservam_indisponibilidade(valor):
    assert app1._fmt_tooltip_mm(valor) == "N/D"
    assert app1._format_scatter_label_value(valor, {}) == "N/D"
    assert app1._formatar_ptbr_memoria_roe(valor) == "N/D"
    assert app1._formatar_valor_cdsfn(valor) == "N/D"
    texto = app1._tooltip_ratio_peers("Carteira de Crédito* / PL", valor, 0, valor)
    assert texto.endswith("= N/D")
    assert "N/A" not in texto
    assert app1._fmt_tooltip_mm(0) != "N/D"

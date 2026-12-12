import pandas as pd
import pytest

import app1


@pytest.mark.parametrize("texto,mes", [
    ("1/2025", 3), ("3/2025", 9), ("03/2025", 3), ("01/2025", 1),
    ("02/2025", 2), ("04/2025", 4), ("20253", 3), ("202503", 3),
    ("20250331", 3), ("31/03/2025", 3),
])
def test_competencia_consistente_entre_dre_cache_e_rotulo(texto, mes):
    periodo = app1.extrair_ano_mes_periodo(pd.Series([texto], index=[8]))
    assert periodo.loc[8].tolist() == [2025, mes]
    assert app1._extrair_mes_periodo(texto, None) == mes
    assert app1.formatar_periodo_mm_yyyy(texto) == f"{mes:02d}/2025"
    assert app1._periodo_ref_cache(texto) == f"2025{mes:02d}"


def test_chave_e_anualizacao_sem_data_inventada():
    assert app1.normalizar_periodo_chave("20253") == "03/2025"
    assert app1.periodo_para_exibicao("03/2025") == "Mar/25"
    assert app1._periodo_ref_cache("202513") == ""
    assert pd.isna(app1._fator_anualizacao(None))
    assert app1.formatar_periodo_mm_yyyy("3/2025", False) == "03/2025"

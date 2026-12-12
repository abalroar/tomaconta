import pandas as pd
import pytest

from utils.ifdata_cache.availability import display_period_to_api
from utils.ifdata_cache.critical_screens import _normalize_bloprud_frame, _normalize_principal_metrics
from utils.ifdata_cache.derived_metrics import _anualizar_serie_por_periodo
from utils.ifdata_cache.diagnostics import normalize_period_reference


@pytest.mark.parametrize("periodo,referencia", [
    ("03/2025", "202503"), ("3/2025", "202509"), ("01/2025", "202501"),
    ("30/06/2025", "202506"), ("202503", "202503"),
])
def test_consistencia_do_periodo_em_diagnostico_e_disponibilidade(periodo, referencia):
    assert normalize_period_reference(periodo) == referencia
    assert display_period_to_api(periodo) == referencia


def test_marco_mensal_nao_anualiza_como_setembro():
    valores = pd.Series([1, 1, 1])
    anual = _anualizar_serie_por_periodo(valores, pd.Series(["03/2025", "3/2025", "202513"]))
    assert anual.iloc[:2].tolist() == pytest.approx([4, 12 / 9])
    assert pd.isna(anual.iloc[2])
    principal = pd.DataFrame({
        "InstituiçãoKey": ["a", "a"],
        "Período": ["03/2025", "inválido"],
        "Lucro Líquido Acumulado YTD": [2, 3],
        "Patrimônio Líquido": [100, 100],
    })
    fatores = _normalize_principal_metrics(principal)["Trace::Fator Anualização"]
    assert fatores.iloc[0] == 4
    assert pd.isna(fatores.iloc[1])


def test_data_base_valida_data_brasileira_e_ignora_data_invalida():
    dados = pd.DataFrame({"DATA_BASE": ["31/03/2025", "202503", "202503.0", "20250332"]})
    recorte = _normalize_bloprud_frame(dados, ["1/2025"])
    assert recorte["DATA_BASE"].tolist() == ["31/03/2025", "202503", "202503.0"]


def test_lucro_semestral_sem_junho_do_mesmo_codigo_fica_fora_do_ytd():
    principal = pd.DataFrame({
        "InstituiçãoKey": ["a", "a", "a", "b", "b"],
        "CodInst": ["01", "01", "02", "03", "03"],
        "Período": ["4/2024", "2/2025", "3/2025", "4/2025", "2/2025"],
        "Lucro Líquido Acumulado YTD": [40, 15, 8, 24, 0],
        "Patrimônio Líquido": [100] * 5,
    })
    resultado = _normalize_principal_metrics(principal)
    assert pd.isna(resultado.at[0, "Lucro Líquido Acumulado YTD"])
    assert pd.isna(resultado.at[2, "Lucro Líquido Acumulado YTD"])
    assert pd.isna(resultado.at[2, "ROE Ac. Anualizado (%)"])
    assert resultado.at[2, "Lucro Líquido Trimestral"] == 8
    assert resultado.at[3, "Lucro Líquido Acumulado YTD"] == 24


def test_lucro_sem_coluna_bruta_preserva_semestral_em_reprocessamento():
    principal = pd.DataFrame({
        "InstituiçãoKey": ["Banco A"] * 3,
        "Período": ["2/2025", "3/2025", "4/2025"],
        "Lucro Líquido Acumulado YTD": [100, 40, 70],
    })
    primeira = _normalize_principal_metrics(principal)
    segunda = _normalize_principal_metrics(primeira)
    assert segunda["Lucro Líquido Acumulado YTD"].tolist() == [100, 140, 170]
    assert segunda["Trace::Lucro Líquido Semestral"].tolist() == [100, 40, 70]
    pd.testing.assert_frame_equal(segunda, primeira)

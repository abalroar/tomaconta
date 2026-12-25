"""A montagem das bases calculadas avalia cada valor distinto uma vez, sem mudar o resultado."""
import numpy as np
import pandas as pd
import pytest

from utils.ifdata_cache import critical_screens, derived_metrics
from utils.ifdata_cache.availability import display_period_to_api
from utils.periodos import ano_mes, mapear_unicos


@pytest.mark.parametrize("valores", [
    ["1/2025", "4/2024", "1/2025", "lixo", ""],
    ["1/2025", None, "1/2025", np.nan],
    [202503, 202506, 202503],
    [202503.0, np.nan, 202506.0],
    [],
])
@pytest.mark.parametrize("funcao", [display_period_to_api, ano_mes])
def test_mapear_unicos_equivale_ao_map(valores, funcao):
    serie = pd.Series(valores, index=[f"l{i % 2}" for i in range(len(valores))], name="Período",
                      dtype=None if valores else object)
    pd.testing.assert_series_equal(mapear_unicos(serie, funcao), serie.map(funcao), check_exact=True)


def test_mapear_unicos_chama_uma_vez_por_valor():
    chamadas = []
    mapear_unicos(pd.Series(["a", "b", "a", "a"]), lambda v: chamadas.append(v) or v)
    assert chamadas == ["a", "b"]


def test_media_captacoes_igual_a_media_expansiva_por_grupo():
    rng = np.random.default_rng(7)
    linhas = [(f"Banco {b}", f"{t}/{a}") for b in range(12) for a in (2022, 2023, 2024) for t in (1, 2, 3, 4)]
    linhas += [("Banco 0", "sem data"), ("Banco 1", "")]
    dre = pd.DataFrame(linhas, columns=["Instituição", "Período"]).sample(frac=1, random_state=3)
    saldos = rng.normal(1e9, 1e12, len(dre))
    saldos[rng.random(len(dre)) < 0.2] = np.nan
    principal = dre.assign(**{"Captações": saldos})

    obtido = derived_metrics._media_captacoes_ytd(dre, principal)

    base = principal.assign(ordem=range(len(dre)))
    base[["ano", "mes"]] = [ano_mes(p) for p in base["Período"]]
    validas = base.dropna(subset=["ano", "mes"]).sort_values(["Instituição", "ano", "mes", "Período", "ordem"])
    esperado = (validas.groupby(["Instituição", "ano"])["Captações"]
                .transform(lambda s: s.expanding().mean()).reindex(dre.index))
    np.testing.assert_array_equal(obtido.to_numpy(), esperado.to_numpy())
    assert obtido.index.equals(dre.index)


def test_auditoria_lista_todas_as_grafias_em_conflito():
    quadro = pd.DataFrame({
        "Instituição": ["Alfa", "Alfa", "Alfa", "Beta", "Beta"],
        "InstituiçãoRaw": ["ALFA S.A.", "Alfa", "Alfa", "Beta", "Beta"],
        "InstituiçãoKey": ["ALFA", "ALFA", "ALFA", "BETA", "BETA"],
        "Período": ["1/2025", "1/2025", "2/2025", "1/2025", "1/2025"],
    }, index=[5, 5, 1, 0, 9])
    auditoria = critical_screens._collect_variant_audit(quadro, None, pd.DataFrame())
    assert auditoria["dedupe_conflicts"] == {"ALFA|1/2025": ["ALFA S.A.", "Alfa"]}
    assert auditoria["canonical_variants"] == {"Alfa": ["ALFA S.A.", "Alfa"], "Beta": ["Beta"]}


@pytest.mark.parametrize("valor,esperado", [
    (1.5, 1.5), (0.0, 0.0), (float("inf"), float("inf")), (float("nan"), None), (np.float64("nan"), None),
    (np.float64(2.5), 2.5), (3, 3.0), ("4.5", 4.5), ("x", None), (None, None), (pd.NA, None),
])
def test_conversao_numerica_preservada(valor, esperado):
    obtido = critical_screens._coerce_numeric_value(valor)
    assert obtido == esperado and type(obtido) is type(esperado)

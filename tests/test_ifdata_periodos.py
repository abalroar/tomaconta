import pandas as pd
import pytest

from utils.ifdata_cache.availability import display_period_to_api
from utils.ifdata_cache.critical_screens import _normalize_bloprud_frame, _normalize_principal_metrics
from utils.ifdata_cache.derived_metrics import _anualizar_serie_por_periodo, pl_abertura_roe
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


def test_pl_abertura_prioriza_codigo_e_pontes_apenas_no_par_de_periodos():
    dados = pd.DataFrame({
        "Instituição": ["A", "B", "A", "A", "A"],
        "CodInst": [None, None, "C1", "C2", "C2"],
        "Período": ["4/2024", "4/2024", "4/2025", "2/2026", "4/2026"],
        "Patrimônio Líquido": [20, 40, 60, 80, 100],
        "Lucro Líquido Acumulado YTD": [0, 0, 0, 12, 20],
    })
    abertura = "Trace::PL Dez Ano Anterior"
    completo = _normalize_principal_metrics(dados)
    assert completo.at[2, abertura] == 20
    assert pd.isna(completo.at[3, abertura])
    assert pd.isna(completo.at[3, "ROE Ac. YTD an. (%)"])
    for i, anterior in [(2, 0), (3, 2), (4, 2)]:
        recorte = _normalize_principal_metrics(dados.iloc[[i, anterior]])
        pd.testing.assert_series_equal(recorte.loc[[i], abertura], completo.loc[[i], abertura])


def test_pl_abertura_acompanha_codigo_quando_nome_muda():
    dados = pd.DataFrame({
        "Instituição": ["Listo SCD", "Listo IP", "Listo SCD"],
        "CodInst": ["C0084930", "C0088383", "C0088383"],
        "Período": ["4/2025", "4/2025", "2/2026"],
        "Patrimônio Líquido": [100, 200, 300],
        "Lucro Líquido Acumulado YTD": [0, 0, 10],
    })
    calculado = _normalize_principal_metrics(dados)
    assert calculado.at[2, "Trace::PL Dez Ano Anterior"] == 200
    assert calculado.at[2, "ROE Ac. YTD an. (%)"] == pytest.approx(20 / 250)


def test_pl_abertura_em_recorte_estreito_bloqueia_ponte_nominal_ambigua():
    dezembro = pd.DataFrame({
        "Instituição": ["A", "B", "B", "C"], "Patrimônio Líquido": [100, 200, 300, 400],
    })
    atual = pd.DataFrame({"Instituição": ["A", "A", "B", "C"], "CodInst": ["01", "02", "03", "04"]})
    pl = pl_abertura_roe(atual, dezembro)
    assert pl.iloc[:3].isna().all()
    assert pl.iloc[3] == 400
    bruto = pl_abertura_roe(atual.drop(columns="CodInst"), dezembro)
    assert bruto.iloc[:3].isna().all()
    assert bruto.iloc[3] == 400

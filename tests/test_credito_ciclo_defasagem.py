import numpy as np
import pandas as pd

from utils.sgs_credit_analytics import correlacao_por_defasagem, ipca_12m, melhor_defasagem


def test_encontra_a_defasagem_sintetica():
    rng = np.random.default_rng(7)
    indice = pd.date_range("2011-01-01", periods=180, freq="MS")
    causa = pd.Series(np.cumsum(rng.normal(size=180)), index=indice)
    resposta = causa.shift(5) * 2 + rng.normal(scale=.05, size=180)
    tabela = correlacao_por_defasagem(resposta, causa)
    k, r = melhor_defasagem(tabela)
    assert k == 5 and r > .95
    assert list(tabela.index) == list(range(25))


def test_amostra_curta_vira_nan():
    indice = pd.date_range("2025-01-01", periods=20, freq="MS")
    serie = pd.Series(range(20), index=indice, dtype=float)
    tabela = correlacao_por_defasagem(serie, serie)
    assert tabela["r"].isna().all()
    assert melhor_defasagem(tabela)[0] is None


def test_ipca_12m_acumula_doze_meses():
    indice = pd.date_range("2025-01-01", periods=13, freq="MS")
    mensal = pd.Series([1.0] * 13, index=indice)
    acumulado = ipca_12m(mensal)
    assert acumulado.iloc[:11].isna().all()
    assert round(acumulado.iloc[11], 4) == round((1.01 ** 12 - 1) * 100, 4)


def test_diagnostico_com_os_dados_publicados():
    from tabs import mercado_credito as M
    dados = pd.read_parquet("data/bundled/mercado_credito_sgs/dados.parquet")
    historia = dados.pivot_table(index="data", columns="serie", values="valor", aggfunc="last").astype(float)
    tabela = M.diagnostico_defasagens(historia)
    assert len(tabela) == len(M.PARES_DEFASAGEM)
    # A PJ responde à Selic mais tarde que a PF, e as duas com sinal positivo.
    pf, pj = tabela.loc["Inadimplência PF × Selic"], tabela.loc["Inadimplência PJ × Selic"]
    assert 3 <= pf.melhor < pj.melhor <= 18
    assert pf.r_melhor > .5 and pj.r_melhor > .5
    html = M._diagnostico_html(tabela, "jan/11")
    assert html.count("<tr>") == len(tabela) + 1


def test_comparacoes_por_mes_calendario_e_base_zero():
    from tabs.mercado_credito import _macro_ciclo, _defasada
    from utils.sgs_credit_analytics import real_yoy, yoy_pp
    datas = pd.date_range("2023-01-31", periods=17, freq="ME")
    serie = pd.Series(np.arange(100., 117.), index=datas).drop(datas[1])
    serie.loc[datas[2]] = 0
    historia = serie.to_frame("renda_familias_real")
    assert yoy_pp(serie).loc[datas[12]] == 12
    assert pd.isna(yoy_pp(serie).loc[datas[13]])
    assert _defasada(historia, "renda_familias_real", 1, datas).loc[datas[4]] == 103
    assert pd.isna(_defasada(historia, "renda_familias_real", 1, datas).loc[datas[2]])
    crescimento = real_yoy(serie, pd.Series(100., index=serie.index))
    renda = _macro_ciclo(historia)["renda_real_12m"]
    for medida in (crescimento, renda):
        assert np.isclose(medida.loc[datas[12]], 12)
        assert medida.loc[datas[13:15]].isna().all()


def test_mes_omitido_e_mes_nulo_tem_o_mesmo_efeito_nas_defasagens():
    datas = pd.date_range("2011-01-01", periods=72, freq="MS")
    causa = pd.Series(np.random.default_rng(14).normal(size=72), index=datas)
    resposta = causa.shift(3)
    causa.loc[datas[26]] = np.nan
    completo = correlacao_por_defasagem(resposta, causa)
    irregular = correlacao_por_defasagem(resposta, causa.dropna())
    pd.testing.assert_frame_equal(completo, irregular)


def test_ipca_rompe_encadeamento_e_variacao_retorna_apos_doze_taxas_validas():
    from tabs.mercado_credito import _real_growth_frame
    from utils.sgs_credit_analytics import build_ipca_index
    datas = pd.date_range("2023-01-01", periods=16, freq="MS")
    mensal = pd.Series(1., index=datas)
    mensal.loc[datas[1]] = np.nan
    for taxas in (mensal, mensal.dropna()):
        nivel = build_ipca_index(taxas)
        assert nivel.loc[datas[0]] == 101 and nivel.loc[datas[2]:].isna().all()
        acumulado = ipca_12m(taxas)
        assert pd.isna(acumulado.loc[datas[12]])
        assert np.isclose(acumulado.loc[datas[13]], (1.01**12 - 1) * 100)
    historico = mensal.to_frame("ipca_mensal").assign(saldo_pf_total=100.)
    real = _real_growth_frame(historico, ["saldo_pf_total"]).saldo_pf_total
    assert pd.isna(real.iloc[12]) and np.isclose(real.iloc[13], (1 / 1.01**12 - 1) * 100)


def test_ipca_em_vetor_mensal_tambem_preserva_lacunas():
    from utils.sgs_credit_analytics import build_ipca_index
    assert build_ipca_index(pd.Series([1., np.nan, 1.])).iloc[1:].isna().all()

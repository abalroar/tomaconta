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

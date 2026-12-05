from io import BytesIO

import pandas as pd
import pytest
from openpyxl import load_workbook

from utils import tabela_mensal_credito as T


@pytest.fixture
def historia():
    meses = pd.date_range("2024-01-01", "2026-10-01", freq="MS")
    n = len(meses)
    base = pd.Series(range(n), index=meses, dtype=float)
    dados = {
        "saldo_pf_total": 1000.0 + 10 * base,
        "saldo_livre_pf": 600.0 + 5 * base,
        "saldo_direcionado_pf": 400.0 + 5 * base,
        "concessoes_livre_pf": 50.0 + base,
        "concessoes_direcionado_pf": 20.0 + base,
        "inad_pf": 5.0 + 0.01 * base,
        "taxa_pf_livre": 50.0 + 0.1 * base,
        # Selic do mês corrente não abre coluna: o último mês é o do saldo.
        "selic_aa": 15.0,
    }
    quadro = pd.DataFrame(dados, index=meses)
    quadro.loc[pd.Timestamp("2026-11-01"), "selic_aa"] = 15.0
    return quadro.sort_index()


def test_ultimo_mes_e_o_do_saldo_e_nao_o_da_selic(historia):
    assert T.ultimo_mes(historia) == pd.Timestamp("2026-10-01")


def test_janela_longa_fica_com_dezembros_e_os_ultimos_13_meses(historia):
    meses = T.escolher_meses(historia.index, pd.Timestamp("2026-10-01"))
    assert meses[:2] == [pd.Timestamp("2024-12-01"), pd.Timestamp("2025-10-01")]
    assert len(meses) == 14 and meses[-1] == pd.Timestamp("2026-10-01")


def test_saldo_em_bilhoes_com_variacao_percentual(historia):
    meses = [pd.Timestamp("2026-09-01"), pd.Timestamp("2026-10-01")]
    t = T.montar(historia, "saldo", meses)
    linha, valores, variacao = next(item for item in t.linhas if item[0].rotulo == "Total PF")
    assert valores == [pytest.approx((1000 + 10 * 32) / 1000), pytest.approx((1000 + 10 * 33) / 1000)]
    assert variacao == pytest.approx(((1000 + 330) / (1000 + 210) - 1) * 100)


def test_razoes_variam_em_pontos_percentuais(historia):
    t = T.montar(historia, "inad", [pd.Timestamp("2026-10-01")])
    _, valores, variacao = next(item for item in t.linhas if item[0].rotulo == "Total PF")
    assert valores == [pytest.approx(5.33)] and variacao == pytest.approx(0.12)


def test_total_de_concessoes_so_soma_quando_as_duas_parcelas_existem(historia):
    historia.loc[pd.Timestamp("2026-10-01"), "concessoes_direcionado_pf"] = None
    t = T.montar(historia, "concessoes", [pd.Timestamp("2026-09-01"), pd.Timestamp("2026-10-01")])
    _, valores, _ = next(item for item in t.linhas if item[0].rotulo == "Total PF")
    assert valores[0] == pytest.approx((50 + 32 + 20 + 32) / 1000) and valores[1] is None


def test_linha_sem_serie_some_e_secao_vazia_tambem(historia):
    t = T.montar(historia, "taxa", [pd.Timestamp("2026-10-01")])
    rotulos = [linha.rotulo for linha, _, _ in t.linhas]
    assert rotulos == ["Pessoa física", "Recursos livres"]


def test_excel_tem_uma_aba_por_metrica_com_meses_nas_colunas(historia):
    meses = [pd.Timestamp("2026-09-01"), pd.Timestamp("2026-10-01")]
    livro = load_workbook(BytesIO(T.excel(historia, meses)))
    assert livro.sheetnames == [m.rotulo[:31] for m in T.METRICAS]
    aba = livro["Saldo"]
    assert [aba.cell(4, c).value for c in range(1, 5)] == ["Produto", "Set/26", "Out/26", "Var. 12 meses (%)"]


def test_html_marca_negativos_e_usa_virgula_decimal(historia):
    t = T.montar(historia, "crescimento", [pd.Timestamp("2026-10-01")])
    texto = T.html(t)
    assert "Crescimento em 12 meses" in texto and "," in texto

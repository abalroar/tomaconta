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
    assert livro.sheetnames == ["Foto do mês", *[m.rotulo[:31] for m in T.METRICAS]]
    aba = livro["Saldo"]
    assert [aba.cell(4, c).value for c in range(1, 5)] == ["Produto", "Set/26", "Out/26", "Var. 12 meses (%)"]


def test_html_marca_negativos_e_usa_virgula_decimal(historia):
    t = T.montar(historia, "crescimento", [pd.Timestamp("2026-10-01")])
    texto = T.html(t)
    assert "Crescimento em 12 meses" in texto and "," in texto


def test_metricas_do_produto_saem_do_registro_pelo_titulo_oficial():
    from utils.sgs_credit_registry import SGS_SERIES
    linha = next(l for l in T.LINHAS if l.series.get("saldo") == "saldo_livre_pf_composicao_dividas")
    assert linha.series["taxa"] == "taxa_livre_pf_composicao_dividas"
    assert linha.series["inad"] == "inad_livre_pf_composicao_dividas"
    # Concessões ficam 92 códigos depois do saldo em todo o bloco SGS.
    saldo, concessoes = (SGS_SERIES[linha.series[c]].code for c in ("saldo", "concessoes"))
    assert concessoes == saldo + 92
    # Séries antigas, com outro padrão de apelido, também são achadas pelo título.
    livre_pf = next(l for l in T.LINHAS if l.series.get("saldo") == "saldo_livre_pf")
    assert livre_pf.series["taxa"] == "taxa_pf_livre"


def test_toda_serie_das_linhas_esta_registrada_e_concessoes_seguem_o_saldo():
    from utils.sgs_credit_registry import SGS_SERIES
    for linha in T.LINHAS:
        for chave, alias in linha.series.items():
            for nome in (alias,) if isinstance(alias, str) else alias:
                assert nome in SGS_SERIES or nome.endswith("_derivado"), (linha.rotulo, chave, nome)
        saldo, conc = linha.series.get("saldo"), linha.series.get("concessoes")
        if isinstance(conc, str) and saldo in SGS_SERIES and conc.startswith("concessoes_livre") is saldo.startswith("saldo_livre"):
            if 20540 <= SGS_SERIES[saldo].code <= 20621 and 20632 <= SGS_SERIES[conc].code <= 20713:
                assert SGS_SERIES[conc].code == SGS_SERIES[saldo].code + 92, linha.rotulo


def test_foto_do_mes_traz_nivel_e_variacoes_por_metrica(historia):
    foto = T.montar_foto(historia, pd.Timestamp("2026-10-01"))
    linha, valores = next(item for item in foto.linhas if item[0].rotulo == "Total PF")
    por_coluna = {(c.grupo, c.rotulo, c.calculo): v for c, v in zip(T.COLUNAS_FOTO, valores)}
    saldo = {c.calculo: v for c, v in zip(T.COLUNAS_FOTO, valores) if c.metrica == "saldo"}
    assert saldo["nivel"] == pytest.approx(1.330)
    assert saldo["mes"] == pytest.approx((1330 / 1320 - 1) * 100)
    assert saldo["ano"] == pytest.approx((1330 / 1210 - 1) * 100)
    inad = {c.calculo: v for c, v in zip(T.COLUNAS_FOTO, valores) if c.metrica == "inad"}
    assert inad == {"nivel": pytest.approx(5.33), "mes": pytest.approx(0.01), "ano": pytest.approx(0.12)}
    conc = {c.calculo: v for c, v in zip(T.COLUNAS_FOTO, valores) if c.metrica == "concessoes"}
    fluxo = lambda k: (50 + k) + (20 + k)  # noqa: E731
    assert conc["acum"] == pytest.approx(sum(fluxo(k) for k in range(22, 34)) / 1000)
    assert conc["acum_ano"] == pytest.approx(
        (sum(fluxo(k) for k in range(22, 34)) / sum(fluxo(k) for k in range(10, 22)) - 1) * 100)
    assert por_coluna  # todas as colunas montadas


def test_acumulado_em_12_meses_exige_os_12_meses(historia):
    historia.loc[pd.Timestamp("2026-03-01"), "concessoes_livre_pf"] = None
    foto = T.montar_foto(historia, pd.Timestamp("2026-10-01"))
    _, valores = next(item for item in foto.linhas if item[0].rotulo == "Total PF")
    conc = {c.calculo: v for c, v in zip(T.COLUNAS_FOTO, valores) if c.metrica == "concessoes"}
    assert conc["acum"] is None and conc["nivel"] is not None


def test_crescimento_de_produto_que_partiu_de_zero_fica_sem_dado(historia):
    historia["saldo_livre_pf"] = 0.0
    historia.loc[pd.Timestamp("2026-10-01"), "saldo_livre_pf"] = 5.0
    t = T.montar(historia, "crescimento", [pd.Timestamp("2026-10-01")])
    _, valores, _ = next(item for item in t.linhas if item[0].rotulo == "Recursos livres")
    assert valores == [None]


def test_foto_vira_slides_editaveis_com_continuacao_da_secao(historia):
    from pptx import Presentation
    foto = T.montar_foto(historia, pd.Timestamp("2026-10-01"))
    prs = Presentation(BytesIO(T.pptx_foto(foto, linhas_por_slide=2)))
    tabelas = [next(s.table for s in slide.shapes if s.has_table) for slide in prs.slides]
    assert len(tabelas) >= 2
    assert tabelas[0].cell(1, 1).text == "Mês" and tabelas[0].cell(0, 1).text == "Saldo (R$ bi)"
    assert any("(continuação)" in t.cell(2, 0).text for t in tabelas[1:])


def test_html_da_foto_agrupa_as_colunas_por_metrica(historia):
    texto = T.html_foto(T.montar_foto(historia, pd.Timestamp("2026-10-01")))
    assert 'colspan="3" style="text-align:center">Saldo (R$ bi)' in texto and "Δ 12m p.p." in texto and "Out/26" in texto


def test_variacao_que_arredonda_a_zero_sai_sem_sinal_e_sem_vermelho():
    from utils.tabela_mensal_credito import _negativo, formatar

    assert formatar(-0.04, 1, sinal=True) == "0,0"
    assert formatar(-0.06, 1, sinal=True) == "−0,1"
    assert formatar(0.04, 1, sinal=True) == "0,0"
    assert not _negativo(-0.04, 1)
    assert _negativo(-0.06, 1)

"""SCR.data por segmento prudencial: leitura do leiaute planilha e cálculos da tela."""
from io import BytesIO

import pandas as pd
import pytest

from utils import scr_segmento_analise as A
from utils.ifdata_cache.scr_segmento import COLUNAS, agregar_csv_mensal, meses_incompletos

CABECALHO = (
    "data_base;uf;tcb;sr;cliente;ocupacao;cnae_secao;cnae_subclasse;porte;modalidade;origem;indexador;"
    "numero_de_operacoes;a_vencer_ate_90_dias;a_vencer_de_91_ate_360_dias;a_vencer_de_361_ate_1080_dias;"
    "a_vencer_de_1081_ate_1800_dias;a_vencer_de_1801_ate_5400_dias;a_vencer_acima_de_5400_dias;"
    "vencido_acima_de_15_dias;carteira_ativa;carteira_inadimplida_arrastada;ativo_problematico"
)


def _linha(sr, cliente, porte, modalidade, carteira, inad, ativo, uf="SP", cnae='"-"'):
    zeros = ";".join(["0,00"] * 7)
    return (f"2026-03-31;{uf};-;{sr};{cliente};PF - Aposentado;{cnae};\"-\";{cliente} - {porte}          ;"
            f"{cliente} - {modalidade};Sem destinação;Prefixado;10;{zeros};{carteira};{inad};{ativo}")


def test_csv_mensal_agrega_no_grao_do_painel_e_tira_prefixos():
    texto = "﻿" + "\n".join([
        CABECALHO,
        _linha("S1", "PF", "Até 1 salário mínimo", "Cartão de crédito", "1000,50", "100,00", "150,00"),
        _linha("S1", "PF", "Até 1 salário mínimo", "Cartão de crédito", "2.000,00", "50,00", "60,00", uf="RJ"),
        # CNAE entre aspas com ponto e vírgula não pode deslocar as colunas.
        _linha("S3", "PJ", "Micro", "Capital de giro", "500,00", "25,00", "40,00",
               cnae='"Comércio; reparação de veículos"'),
    ]) + "\n"
    resultado = agregar_csv_mensal(BytesIO(texto.encode("utf-8")))
    assert list(resultado.columns) == COLUNAS
    assert len(resultado) == 2
    pf = resultado[resultado["cliente"] == "PF"].iloc[0]
    assert pf["data_base"] == "2026-03"
    assert pf["porte"] == "Até 1 salário mínimo"
    assert pf["modalidade"] == "Cartão de crédito"
    assert pf["carteira_ativa"] == pytest.approx(3000.50)
    pj = resultado[resultado["cliente"] == "PJ"].iloc[0]
    assert (pj["sr"], pj["porte"], pj["modalidade"]) == ("S3", "Micro", "Capital de giro")


def _mes(data_base, valores):
    return pd.DataFrame([
        {"data_base": data_base, "sr": seg, "cliente": "PF", "modalidade": "Veículos", "porte": "Micro",
         "carteira_ativa": valor, "carteira_inadimplida_arrastada": 0.0, "ativo_problematico": 0.0}
        for seg, valor in valores.items()
    ])


def test_mes_truncado_na_fonte_e_detectado_mesmo_em_sequencia():
    cheio = {"S1": 4600.0, "S2": 990.0, "S3": 930.0, "S4": 400.0, "S5": 260.0}
    truncado = {"S3": 54.0, "S4": 232.0, "S5": 255.0}
    dados = pd.concat([
        _mes("2026-07", cheio), _mes("2026-08", truncado), _mes("2026-09", truncado),
        _mes("2026-10", cheio),
    ])
    assert meses_incompletos(dados) == {
        "2026-08": ["S1", "S2", "S3"],
        "2026-09": ["S1", "S2", "S3"],
    }


def _base():
    linhas = []
    for mes, fator in (("2025-01", 1.0), ("2025-02", 1.1), ("2026-01", 1.5), ("2026-02", 2.0)):
        for seg, carteira in (("S1", 100.0), ("S2", 50.0), ("S3", 30.0), ("S4", 20.0), ("S5", 10.0)):
            for cliente, produto, porte in (("PF", "Veículos", "Até 1 salário mínimo"),
                                            ("PJ", "Capital de giro", "Micro")):
                linhas.append({
                    "data_base": mes, "sr": seg, "cliente": cliente, "modalidade": produto, "porte": porte,
                    "carteira_ativa": carteira * fator, "carteira_inadimplida_arrastada": carteira * fator * 0.05,
                    "ativo_problematico": carteira * fator * 0.08,
                })
    return A.preparar(pd.DataFrame(linhas))


def test_grupos_recalculam_a_inadimplencia_pela_soma_e_nao_pela_media():
    dados = _base()
    dados.loc[(dados["sr"] == "S2") & (dados["cliente"] == "PF"), "carteira_inadimplida_arrastada"] *= 4
    series = A.series_por_grupo(dados, A.AGRUPAMENTOS_PRONTOS["S1 vs demais"])
    mes = pd.Timestamp("2026-02-01")
    demais = dados[(dados["mes"] == mes) & (dados["sr"] != "S1")]
    esperado = demais["carteira_inadimplida_arrastada"].sum() / demais["carteira_ativa"].sum() * 100
    assert series["inadimplencia"].loc[mes, "Demais"] == pytest.approx(esperado)
    assert series["participacao"].loc[mes].sum() == pytest.approx(100)


def test_crescimento_e_adicao_usam_o_mesmo_mes_do_ano_anterior_com_lacunas():
    series = A.series_por_grupo(_base(), A.AGRUPAMENTOS_PRONTOS["S1–S5 separados"])
    # Os meses ausentes viram lacuna no calendário contínuo; o deslocamento de
    # 12 posições continua caindo no mesmo mês do ano anterior.
    assert len(series["carteira"]) == 14
    assert series["crescimento_aa"].loc[pd.Timestamp("2026-02-01"), "S1"] == pytest.approx((2.0 / 1.1 - 1) * 100)
    assert series["adicao_12m"].loc[pd.Timestamp("2026-01-01"), "S1"] == pytest.approx(2 * 100 * 0.5)
    assert pd.isna(series["adicao_mes"].loc[pd.Timestamp("2025-03-01"), "S1"])


def test_filtro_de_tomador_produto_e_porte():
    dados = _base()
    pj = A.filtrar_escopo(dados, tomador="Pessoa jurídica")
    assert set(pj["cliente"]) == {"PJ"}
    nada = A.filtrar_escopo(dados, tomador="Pessoa física", produtos=["Capital de giro"])
    assert nada.empty
    assert len(A.filtrar_escopo(dados, portes=["Micro"])) == len(pj)


def test_matriz_tem_total_e_rotulos_curtos():
    dados = _base()
    tabela = A.matriz(dados, cliente="PF", metrica="inadimplencia", mes=pd.Timestamp("2026-02-01"))
    assert tabela.index[-1] == "Total" and tabela.columns[-1] == "Total"
    assert tabela.loc["Veículos", "Até 1 SM"] == pytest.approx(5.0)
    assert tabela.loc["Total", "Total"] == pytest.approx(5.0)
    assert pd.isna(tabela.loc["Consignado", "Até 1 SM"])
    crescimento = A.matriz(dados, cliente="PJ", metrica="crescimento_aa", mes=pd.Timestamp("2026-02-01"))
    assert crescimento.loc["Capital de giro", "Micro"] == pytest.approx((2.0 / 1.1 - 1) * 100)


def test_destaques_e_planilha_com_periodos_nas_colunas():
    dados = _base()
    destaques = A.destaques_por_produto(dados, pd.Timestamp("2026-02-01"))
    assert set(destaques["crescimento_aa"].index) == {"Veículos", "Capital de giro"}
    series = A.series_por_grupo(dados, A.AGRUPAMENTOS_PRONTOS["S1–S5 separados"])
    abas = A.para_planilha(series, ("carteira",))
    assert list(abas["Carteira"].index) == list(A.SEGMENTOS)
    assert abas["Carteira"].columns[0] == "01/2025"


TELA = '''
import pandas as pd
from types import SimpleNamespace
from tests.test_scr_segmento import _base
from tabs.credito_porte import render_credito_porte

dados = _base().drop(columns=["mes"])
cache = SimpleNamespace(carregar=lambda: SimpleNamespace(
    sucesso=True, dados=dados, mensagem="", metadata={"meses_incompletos": {"2025-12": ["S1", "S2"]}}))
manager = SimpleNamespace(get_cache=lambda nome: cache)
render_credito_porte(get_cache_manager=lambda: manager)
'''


@pytest.mark.parametrize("aba, agrupamento", [
    ("Segmentos", "S1–S5 separados"),
    ("Segmentos", "Personalizado"),
    ("Produtos e faixas", "S1 vs demais"),
    ("Matriz", "S1+S2 vs S3+S4+S5"),
])
def test_tela_renderiza_as_abas_e_avisa_meses_incompletos(aba, agrupamento):
    from streamlit.testing.v1 import AppTest

    app = AppTest.from_string(TELA, default_timeout=60)
    app.session_state["porte_aba"] = aba
    app.session_state["porte_agrupamento"] = agrupamento
    app.run()
    assert not app.exception, app.exception
    assert app.get("download_button")
    # O aviso dos meses excluídos fica na linha de resumo, com o detalhe no tooltip.
    resumo = next(item for item in app.caption if "excluído" in item.value)
    assert "1 mês excluído" in resumo.value and "Dez/25" in resumo.proto.help


def test_base_publicada_e_lida_direto_e_atualizacao_parcial_preserva_os_meses_antigos(tmp_path):
    import json
    import zipfile

    from utils.ifdata_cache.scr_segmento import SCRSegmentoCache

    def zip_do_ano(ano, meses):
        caminho = tmp_path / f"planilha_{ano}.zip"
        with zipfile.ZipFile(caminho, "w") as pacote:
            for mes in meses:
                linhas = [_linha(seg, "PF", "Micro", "Veículos", "100,00", "5,00", "8,00").replace(
                    "2026-03-31", f"{ano}-{mes:02d}-28") for seg in ("S1", "S2", "S3", "S4", "S5")]
                pacote.writestr(f"planilha_{ano}{mes:02d}.csv", "\n".join([CABECALHO, *linhas]) + "\n")
        return caminho

    publicado = tmp_path / "data" / "bundled" / "scr_segmento"
    publicado.mkdir(parents=True)
    antigo = pd.DataFrame([{"data_base": "2024-09", "sr": seg, "cliente": "PF", "modalidade": "Veículos",
                            "porte": "Micro", "carteira_ativa": 90.0, "carteira_inadimplida_arrastada": 4.0,
                            "ativo_problematico": 6.0} for seg in ("S1", "S2", "S3", "S4", "S5")])
    antigo.to_parquet(publicado / "dados.parquet", index=False)
    (publicado / "metadata.json").write_text(json.dumps({
        "publication_id": "teste-v1", "meses_incompletos": {"2024-10": ["S1", "S3"]}}))

    cache = SCRSegmentoCache(tmp_path)
    lido = cache.carregar()
    assert lido.sucesso and lido.fonte == "cache_local" and len(lido.dados) == 5

    resultado = cache.materialize_history(ano_inicial=2026, ano_final=2026,
                                          zips={2026: zip_do_ano(2026, (1, 2))})
    assert resultado.sucesso, resultado.mensagem
    assert set(resultado.dados["data_base"]) == {"2024-09", "2026-01", "2026-02"}
    metadata = json.loads(cache.arquivo_metadata_runtime.read_text())
    assert metadata["meses_incompletos"] == {"2024-10": ["S1", "S3"]}
    assert metadata["baseline_publication_id"] == "teste-v1"


def test_linhas_quebram_nos_meses_sem_dado_e_cores_fixas_por_segmento():
    from tabs import credito_porte as T
    meses = pd.date_range("2024-01-01", "2024-06-01", freq="MS")
    quadro = pd.DataFrame({"S1": [1, 2, None, 4, 5, 6], "S3": [1, 1, None, 1, 1, 1]}, index=meses, dtype=float)
    fig = T._figura(quadro, titulo="t", sufixo="%")
    assert [t.name for t in fig.data] == ["S1", "S3"]
    assert fig.data[1].line.color == T.CORES_SEGMENTO["S3"]
    assert all(t.connectgaps is not True for t in fig.data)   # o mês sem dado interrompe a linha
    assert fig.layout.xaxis.categoryarray == ("Jan/24", "Fev/24", "Mar/24", "Abr/24", "Mai/24", "Jun/24")
    assert pd.isna(fig.data[0].y[2])
    assert fig.layout.showlegend is False                       # a legenda é única, em HTML
    assert fig.layout.meta["chart_title"] == "t"


def test_tabela_de_segmentos_tem_total_e_variacoes_com_sinal():
    from tabs import credito_porte as T
    dados = _base()
    historico = A.series_por_grupo(dados, A.AGRUPAMENTOS_PRONTOS["S1–S5 separados"])
    mes = pd.Timestamp("2026-02-01")
    html = T._tabela_segmentos(A.posicao_mensal(historico, mes), T._linha_total(A.series_total(dados), mes), mes)
    assert "Total do recorte" in html and "Posição em Fev/26" in html
    assert html.count("<tr") == 2 + len(A.posicao_mensal(historico, mes)) + 1


def test_eixo_de_meia_largura_vai_de_seis_em_seis_meses_a_partir_do_ultimo():
    from tabs import credito_porte as T
    meses = pd.date_range("2023-08-01", "2026-07-01", freq="MS")
    valores, rotulos = T._ticks(meses, compacto=True)
    assert rotulos[-1] == "Jul/26" and rotulos[-2] == "Jan/26" and len(rotulos) == 6
    assert len(T._ticks(meses, compacto=False)[1]) == 12


@pytest.mark.parametrize("n, compacto, marcas", [(1, True, 1), (36, True, 6), (36, False, 12)])
def test_eixo_mensal_usa_as_mesmas_categorias_das_series(n, compacto, marcas):
    from tabs import credito_porte as T

    meses = pd.date_range(end="2026-07-01", periods=n, freq="MS")
    fig = T._figura(pd.DataFrame({"S1": range(n)}, index=meses), titulo="Teste", compacto=compacto)
    eixo = fig.layout.xaxis
    assert eixo.type == "category" and eixo.range is None
    assert eixo.ticks == ""
    assert eixo.categoryarray == fig.data[0].x
    assert len(eixo.tickvals) == marcas and eixo.tickvals == eixo.ticktext
    assert set(eixo.tickvals) <= set(eixo.categoryarray)
    assert eixo.tickvals[-1] == "Jul/26"


def test_pptx_mantem_meses_de_anos_distintos_valores_e_lacunas():
    from zipfile import ZipFile

    from openpyxl import load_workbook
    from openpyxl.utils.datetime import from_excel
    from pptx import Presentation
    from tabs.credito_porte import _figura
    from utils.sgs_credit_pptx_export import exportar_figuras_pptx, figura_para_painel

    meses = pd.date_range("2023-08-01", periods=36, freq="MS")
    valores = list(range(36))
    valores[12] = None
    fig = _figura(pd.DataFrame({"S1": valores}, index=meses), titulo="Carteira")
    assert figura_para_painel(fig).ordem_categorias == meses.strftime("%Y-%m").tolist()

    blob, _ = exportar_figuras_pptx([fig], titulo_deck="Crédito por porte")
    slide = Presentation(BytesIO(blob)).slides[0]
    grafico = next(forma.chart for forma in slide.shapes if forma.has_chart)
    assert grafico.category_axis.tick_labels.number_format == "[$-416]mmm/yy"
    assert [from_excel(float(c)) for c in grafico.plots[0].categories] == meses.tolist()
    assert list(grafico.series[0].values) == valores
    with ZipFile(BytesIO(blob)) as pptx:
        planilha = next(nome for nome in pptx.namelist() if nome.endswith(".xlsx"))
        linhas = list(load_workbook(BytesIO(pptx.read(planilha)), data_only=True).active.values)
    assert linhas[1:] == list(zip(meses, valores))

    fig = _figura(pd.DataFrame({"S1": [4.74]}, index=meses[:1]), titulo="Inadimplência", sufixo="%", casas=2)
    blob, _ = exportar_figuras_pptx([fig], titulo_deck="Crédito por porte")
    slide = Presentation(BytesIO(blob)).slides[0]
    grafico = next(forma.chart for forma in slide.shapes if forma.has_chart)
    celula = load_workbook(BytesIO(grafico.part.chart_workbook.xlsx_part.blob)).active["B2"]
    assert celula.value == pytest.approx(0.0474)
    assert grafico.value_axis.tick_labels.number_format == celula.number_format == "0.00%"


def test_pptx_risco_e_crescimento_usa_bolhas_com_os_tres_valores(monkeypatch):
    from pptx import Presentation
    from pptx.enum.chart import XL_CHART_TYPE
    from tabs import credito_porte as T
    from utils.sgs_credit_pptx_export import exportar_figuras_pptx

    mes = pd.Timestamp("2026-07-01")
    leitura = pd.DataFrame({"Carteira 12m (%)": [-3.2, 6.0], "Inadimplência (%)": [2.34, 0.0],
                            "Carteira (R$ bi)": [14.5, 10.0]}, index=["A", "B"])
    total = {k: pd.DataFrame({"Total": [1.]}, index=[mes]) for k in ("crescimento_aa", "inadimplencia")}
    figuras = []
    monkeypatch.setattr(T, "_mostrar", lambda fig, *a, **kw: figuras.append(fig))
    T._risco_crescimento(leitura, total, mes)
    blob, _ = exportar_figuras_pptx(figuras, titulo_deck="Produtos")
    slide = Presentation(BytesIO(blob)).slides[0]
    grafico = next(forma.chart for forma in slide.shapes if forma.has_chart)
    assert grafico.chart_type == XL_CHART_TYPE.BUBBLE
    assert len(grafico.series) == len(leitura)
    assert not grafico._chartSpace.xpath(".//c:dateAx")
    for serie, linha in zip(grafico.series, leitura.values):
        assert [float(serie._ser.xpath(f"./c:{tag}//c:pt/c:v")[0].text)
                for tag in ("xVal", "yVal", "bubbleSize")] == pytest.approx(linha)


def test_destaques_mostram_apenas_produtos_com_referencia():
    from tabs import credito_porte as T
    html = T._html_destaques((
        ("A", pd.Series({"Cartão": 12.3}), lambda v: f"{v}"),
        ("B", pd.Series(dtype=float), lambda v: f"{v}"),
    ))
    assert html.count("<tr>") == 1 and "Cartão" in html and "Sem base de comparação" in html


def test_foto_do_mes_usa_referencias_de_calendario_e_separa_zero_de_ausencia():
    from tabs.credito_porte import _intervalo, _resumo_mensal

    dados = _base()
    series = A.series_por_grupo(dados, A.AGRUPAMENTOS_PRONTOS["S1–S5 separados"])
    foto = A.posicao_mensal(series, pd.Timestamp("2026-01-01"))
    assert pd.isna(foto.loc["S1", "Inad. mês (p.p.)"])
    assert foto.loc["S1", "Inad. 12m (p.p.)"] == pytest.approx(0)
    assert foto.loc["S1", "Carteira 12m (%)"] == pytest.approx(50)
    resumo = _resumo_mensal(A.series_total(dados), pd.Timestamp("2026-01-01"))
    assert pd.isna(resumo.loc["Carteira ativa", "Variação no mês"])
    assert resumo.loc["Inadimplência", "Variação em 12 meses"] == pytest.approx(0)
    meses = pd.DatetimeIndex(["2025-01-01", "2025-04-01", "2026-02-01"])
    assert _intervalo(meses, "12M") == (meses[1], meses[-1])
    dados.loc[dados["mes"] == meses[0], "carteira_ativa"] = 0.0
    saldo = A.matriz(dados, cliente="PF", metrica="carteira", mes=meses[0])
    assert saldo.loc["Veículos", "Até 1 SM"] == 0.0
    assert pd.isna(saldo.loc["Veículos", "Sem rendimento"])
    assert pd.isna(A.series_total(dados)["inadimplencia"].loc[meses[0], "Total"])

"""Tela de pagamentos: séries, construtores dos gráficos, exportação e a página no AppTest."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pandas as pd
import pytest
from pptx import Presentation
from streamlit.testing.v1 import AppTest

from tabs import pagamentos as T
from utils.tc_design import css_datas_grafico
from utils import spb_painel as P

RAIZ = Path(__file__).resolve().parents[1]
BUNDLED = RAIZ / "data" / "bundled" / "spb_meios_pagamento"


# ---------------------------------------------------------------------------
# Séries
# ---------------------------------------------------------------------------


def test_zeros_nas_pontas_viram_lacuna_e_zero_no_meio_fica():
    datas = pd.date_range("2020-03-01", periods=5, freq="3MS")
    wide = pd.DataFrame({"Pix": [0, 0, 5, 6, 7], "DOC": [3, 0, 2, 0, 0]}, index=datas)
    limpo = P.sem_zeros_nas_pontas(wide)
    assert limpo["Pix"].isna().tolist() == [True, True, False, False, False]
    # O zero entre dois valores é dado; os do fim, extinção da série.
    assert limpo["DOC"].tolist()[:3] == [3, 0, 2]
    assert limpo["DOC"].iloc[3:].isna().all()


def test_nucleo_converte_unidades_agrupa_e_trimestre_vira_ultimo_mes():
    df = pd.DataFrame({
        "trimestre": ["2026-03-31", "2026-06-30"],
        "quantidade_pix": [20e6, 22e6], "valor_pix": [10e6, 11e6],
        "quantidade_cartao_credito": [5e6, 6e6], "quantidade_cartao_debito": [4e6, 4e6],
        "valor_cartao_credito": [0.8e6, 0.9e6], "valor_cartao_debito": [0.2e6, 0.2e6],
    })
    largo = P.nucleo_largo(df, mensal=False)
    assert list(largo["quantidade"].index) == [pd.Timestamp("2026-03-01"), pd.Timestamp("2026-06-01")]
    grupos = P.nucleo_por_grupo(largo["quantidade"])
    assert grupos.loc["2026-06-01", "Pix"] == 22.0  # bilhões
    assert grupos.loc["2026-06-01", "Cartões"] == 10.0
    assert P.participacao(grupos).sum(axis=1).round(6).eq(1).all()
    assert P.rotulo_trimestre(pd.Timestamp("2026-06-01")) == "2T26"


def test_janela_nomeada():
    datas = pd.date_range("2015-03-01", "2026-09-01", freq="3MS")
    assert P.inicio_da_janela(datas, "Desde 2019") == pd.Timestamp("2019-03-01")
    assert P.inicio_da_janela(datas, "10A") == pd.Timestamp("2016-12-01")
    assert P.inicio_da_janela(datas, "Máx.") == pd.Timestamp("2015-03-01")


# ---------------------------------------------------------------------------
# Construtores, com a base publicada no repositório
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def series():
    bases = {chave: pd.read_parquet(BUNDLED / f"{chave}.parquet") for chave in T.DATASETS
             if (BUNDLED / f"{chave}.parquet").exists()}
    return T.montar_series(bases)


def test_visao_geral_por_grupo_tem_quatro_graficos_com_as_mesmas_series(series):
    cards = T.cards_visao_geral(series, T.Opcoes())
    assert [c.chave for c in cards] == ["visao_quantidade", "visao_valor",
                                        "visao_part_quantidade", "visao_part_valor"]
    nomes = [[t.name for t in c.fig.data] for c in cards]
    assert all(n == nomes[0] for n in nomes)
    assert nomes[0][0] == "Pix"
    # Nenhuma linha começa em 1T05: a janela padrão vai de 2019 em diante.
    assert min(pd.Timestamp(x) for t in cards[0].fig.data for x in t.x) >= pd.Timestamp("2019-01-01")


def test_visao_geral_mensal_e_por_instrumento(series):
    mensal = T.cards_visao_geral(series, T.Opcoes(frequencia="Mensal"))
    assert {t.name for t in mensal[0].fig.data} <= {"Pix", "TED", "Boleto", "Cheque"}
    escolha = ("Pix", "TED")
    detalhe = T.cards_visao_geral(series, T.Opcoes(abertura="Por instrumento", instrumentos=escolha))
    assert [t.name for t in detalhe[0].fig.data] == list(escolha)


def test_cartoes_mdr_e_intercambio_dividem_a_mesma_escala(series):
    cards = {c.chave: c for c in T.cards_cartoes(series, T.Opcoes())}
    assert {"mdr", "intercambio", "mdr_menos_intercambio", "cartoes_valor",
            "cartoes_ativos", "cartoes_emitidos"} <= set(cards)
    assert list(cards["mdr"].fig.layout.yaxis.range) == list(cards["intercambio"].fig.layout.yaxis.range)
    deck = Presentation(BytesIO(T.pptx(list(cards.values()), "Cartões")))
    mdr, inter, diferenca = [s.chart for s in deck.slides[0].shapes if s.has_chart][:3]
    assert mdr.value_axis.maximum_scale == inter.value_axis.maximum_scale
    assert diferenca.value_axis.tick_labels.number_format == '0.00" p.p."'
    assert list(mdr.plots[0].categories) == [P.rotulo_trimestre(d) for d in cards["mdr"].fig.data[0].x]


def test_pptx_mensal_preserva_datas_numeros_pequenos_e_eixos():
    from openpyxl import load_workbook

    datas = pd.date_range("2024-01-01", periods=24, freq="MS")
    base = pd.DataFrame({"Pix": 8., "Boleto": .3, "Cheque": .006}, index=datas)
    base.loc[datas[8], "Boleto"] = None
    cards = T.cards_visao_geral({"nucleo_men_quantidade": base, "nucleo_men_valor": base},
                                T.Opcoes(frequencia="Mensal"))
    deck = Presentation(BytesIO(T.pptx(cards, "Mensal")))
    quantidade, _, participacao, _ = [s.chart for s in deck.slides[0].shapes if s.has_chart]
    assert quantidade._chartSpace.xpath(".//c:valAx/c:numFmt/@formatCode") == ["#,##0.00", "#,##0.0"]
    assert len(participacao._chartSpace.xpath(".//c:valAx")) == 1
    planilha = load_workbook(BytesIO(quantidade.part.chart_workbook.xlsx_part.blob)).active
    assert [v.value for v in planilha["A"][1:]] == datas.tolist()
    formatos = {v.value: planilha.cell(planilha.max_row, v.column).number_format for v in planilha[1][1:]}
    assert formatos == {"Pix": "#,##0.0", "Boleto": "#,##0.00", "Cheque": "#,##0.000"}


def test_canais_poe_so_a_serie_fora_de_escala_no_eixo_da_direita(series):
    cards = {c.chave: c for c in T.cards_canais(series, T.Opcoes())}
    quantidade = cards["operacoes_quantidade"].fig
    direita = [t.meta["rotulo_limpo"] for t in quantidade.data if t.meta.get("eixo") == "secundario"]
    assert direita == [P.OPERACAO_EIXO_DIREITO]
    assert any("(dir.)" in a.text for a in quantidade.layout.annotations)
    assert not any(t.meta.get("eixo") == "secundario" for t in cards["operacoes_valor"].fig.data)
    # A participação dos canais é a resposta ao problema de escala: soma 100 em cada trimestre.
    soma = pd.DataFrame({t.name: pd.Series(t.y, index=t.x) for t in cards["canais_quantidade"].fig.data}).sum(axis=1)
    assert soma.round(6).eq(100).all()


def test_janela_por_datas(series):
    op = T.Opcoes(janela="Datas", de=pd.Timestamp("2023-03-01"), ate=pd.Timestamp("2024-12-01"))
    datas = {pd.Timestamp(x) for t in T.cards_cartoes(series, op)[0].fig.data for x in t.x}
    assert min(datas) == pd.Timestamp("2023-03-01") and max(datas) == pd.Timestamp("2024-12-01")


@pytest.mark.parametrize("frequencia", ["Mensal", "Trimestral"])
def test_datas_responsivas_preservam_figura_e_recorte_de_um_periodo(series, frequencia):
    op = T.Opcoes(janela="Máx.", frequencia=frequencia)
    card = T.cards_visao_geral(series, op)[0]
    original = card.fig.to_json()
    css = css_datas_grafico(card.fig, f"spb_{card.chave}", trimestral=card.trimestral)
    assert f".st-key-spb_{card.chave}" in css
    assert ":nth-child(1)" not in css
    assert f":nth-child({len(card.fig.layout.xaxis.tickvals)})" not in css
    assert card.fig.to_json() == original

    op.janela = "Datas"
    op.de = op.ate = card.fig.layout.xaxis.tickvals[-1]
    unico = T.cards_visao_geral(series, op)[0]
    assert css_datas_grafico(unico.fig, f"spb_{unico.chave}", trimestral=unico.trimestral) == ""


def test_exportacao_pptx_nativo_e_excel_com_periodos_nas_colunas(series):
    cards = T.cards_canais(series, T.Opcoes())
    apresentacao = Presentation(BytesIO(T.pptx(cards, "Teste")))
    graficos = [s.chart for slide in apresentacao.slides for s in slide.shapes if s.has_chart]
    assert graficos
    planilhas = pd.read_excel(BytesIO(T.excel(cards)), sheet_name=None)
    assert len(planilhas) == len(cards)
    primeira = next(iter(planilhas.values()))
    assert primeira.columns[-1] == "2T26" or primeira.columns[-1][0].isdigit()


# ---------------------------------------------------------------------------
# Página
# ---------------------------------------------------------------------------


def _app() -> AppTest:
    script = f"""
import sys
sys.path.insert(0, {str(RAIZ)!r})
from types import SimpleNamespace
import pandas as pd
import streamlit as _st
from tabs import pagamentos as T
from utils.tc_design import css_datas_grafico
from utils.ifdata_cache.revision_cache import revision_cache_data

# O AppTest desta versão não serializa segmented_control de seleção única; o rádio tem o mesmo contrato.
class _St:
    def __getattr__(self, nome):
        return getattr(_st, nome)
    def segmented_control(self, label, options, default=None, key=None, **kwargs):
        kwargs.pop("format_func", None)
        return _st.radio(label, options, index=list(options).index(default), key=key, **kwargs)
T.st = _St()

BUNDLED = {str(BUNDLED)!r}
def resultado(chave):
    return SimpleNamespace(sucesso=True, dados=pd.read_parquet(f"{{BUNDLED}}/{{chave}}.parquet"))
cache = SimpleNamespace(carregar=lambda: resultado("nucleo_trimestral"), carregar_dataset=resultado)
api = {{
    "get_cache_manager": lambda: SimpleNamespace(get_cache=lambda chave: cache),
    "revision_cache_data": revision_cache_data,
    "_cache_version_token": lambda chave: "teste",
}}
T.render(api)
"""
    return AppTest.from_string(script, default_timeout=60).run()


def test_pagina_percorre_as_areas_sem_erro():
    app = _app()
    assert not app.exception
    html = [bloco.proto.body for bloco in app.get("html")]
    assert any("o Pix fez" in corpo for corpo in html)
    assert sum("tc-secao" in corpo for corpo in html) == 4
    for area in ("Cartões", "Canais", "Metodologia", "Visão geral"):
        app.radio(key="spb_area").set_value(area).run()
        assert not app.exception, area
    app.radio(key="spb_frequencia").set_value("Mensal").run()
    assert not app.exception
    app.radio(key="spb_janela").set_value("Datas").run()
    assert not app.exception
    assert app.selectbox(key="spb_de_Visão geral_Mensal").value is not None


def test_participacoes_e_taxas_sao_decimais_no_quadro_e_no_excel(series):
    import openpyxl

    op = T.Opcoes(janela="Datas", de=pd.Timestamp("2023-01-01"), ate=pd.Timestamp("2023-12-01"))
    cards = T.cards_visao_geral(series, op) + T.cards_cartoes(series, op)
    planilha = openpyxl.load_workbook(BytesIO(T.excel(cards)))
    pix = planilha["Participação na quantidade"]["E2"]
    assert pix.value == pytest.approx(.439688, abs=1e-6)
    assert pix.number_format == "0.00%"
    assert cards[2].fig.data[0].y[-1] == pytest.approx(pix.value * 100)
    mdr = series["mdr"].loc["2023-12-01", "Crédito"]
    assert 0 < mdr < .10
    assert planilha["Taxa de desconto (MDR)"]["E2"].value == pytest.approx(mdr)
    assert planilha["MDR menos intercâmbio"]["E2"].value == pytest.approx(
        100 * (mdr - series["intercambio"].loc["2023-12-01", "Crédito"]))


def test_conclusoes_usam_a_janela_os_instrumentos_e_o_produto(series):
    op = T.Opcoes(janela="Datas", de=pd.Timestamp("2023-01-01"), ate=pd.Timestamp("2023-12-01"))
    texto = T.conclusao_visao_geral(series, op)
    assert "4T23" in texto and "13,0" in texto and "43,97%" in texto
    assert "4T23" in T.conclusao_cartoes(series, op)
    op.produto = "Pix"
    canais = T.conclusao_canais(series, op)
    assert "4T23" in canais and "Pix" in canais
    op.abertura = "Por instrumento"
    op.instrumentos = ("Boleto", "TED")
    assert T.conclusao_visao_geral(series, op) == ""
    op.frequencia = "Mensal"
    assert "dez/23" in T.conclusao_visao_geral(series, op)


def test_cartoes_sem_coluna_ou_competencia_comum():
    mdr = pd.DataFrame({"Crédito": [.02]}, index=[pd.Timestamp("2024-03-01")])
    outra = pd.DataFrame({"Débito": [.01]}, index=[pd.Timestamp("2024-06-01")])
    assert T.conclusao_cartoes({"mdr": mdr, "intercambio": outra}) == ""
    assert T.conclusao_cartoes({"mdr": mdr, "intercambio": outra.rename(columns={"Débito": "Crédito"})}) == ""


def test_carga_parcial_identifica_falha_e_preserva_bases_validas():
    from types import SimpleNamespace

    def ler(chave):
        if chave == "desconto":
            raise OSError("parquet ilegível")
        return SimpleNamespace(sucesso=False, mensagem="arquivo ausente")

    nucleo = pd.DataFrame({"trimestre": ["20261"], "quantidade_pix": [5]})
    cache = SimpleNamespace(carregar=lambda: SimpleNamespace(sucesso=True, dados=nucleo), carregar_dataset=ler)
    series, falhas = T._carregar_series(cache)
    assert not series["nucleo_tri_quantidade"].empty
    assert any("desconto" in f and "OSError" in f for f in falhas)
    assert any("cartoes" in f and "arquivo ausente" in f for f in falhas)


def test_titulos_de_pagamentos_geram_abas_validas_e_unicas(series):
    from dataclasses import replace
    import openpyxl

    original = T.cards_visao_geral(series, T.Opcoes())[0]
    titulo = "Pix: quantidade / valor? [grupo]" * 2
    cards = [replace(original, titulo=t) for t in (titulo, titulo.lower(), titulo)]
    abas = openpyxl.load_workbook(BytesIO(T.excel(cards))).sheetnames
    assert len(set(n.casefold() for n in abas)) == 3
    assert all(len(n) <= 31 for n in abas)

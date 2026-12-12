import io

import pandas as pd
import pytest
from openpyxl import load_workbook

from tabs import rankings


@pytest.mark.parametrize("roe", ["ROE Tri. An. (%)", "ROE Ac. An. (%)"])
def test_tabela_preserva_percentuais_zeros_e_ausencias_no_excel(roe):
    tabela = pd.DataFrame({"Instituição": ["A", "B"], "Basileia (%)": [1.0534, None],
                           "CET1 (%)": [.0127, .0], roe: [.20665, None], "Ativo Total": [100, 200]})
    dados = rankings.excel_tabela(tabela, "06/2026")
    ws = load_workbook(io.BytesIO(dados))["ranking_tabela"]
    assert ws["A2"].value == "06/2026"
    assert ws["C2"].value == 1.0534 and ws["E2"].value == .20665
    assert ws["D3"].value == 0 and ws["E3"].value is None
    assert all(ws[c].number_format == "0.00%" for c in ("C2", "D2", "E2", "D3"))
    assert "%" not in ws["F2"].number_format


def test_hover_capital_mostra_ausencia_sem_converter_zero_em_lacuna():
    capital = pd.DataFrame({"Período": ["1/2026"], "CET1 (%)": [0.0], "AT1 (%)": [float("nan")],
                            "T2 (%)": [None], "Índice de Basileia Total (%)": [26.387]})
    hover = rankings.hover_capital(capital, lambda p: "03/2026")
    assert hover.tolist() == [["03/2026", "0,00%", "N/D", "N/D", "26,39%"]]


def test_comparacao_aceita_selecao_inteira_sem_valor_no_periodo_base():
    df = pd.DataFrame({"Período": ["1/2026", "2/2026", "2/2026"],
                       "Instituição": ["A", "A", "B"], "ROE": [.25, None, .10]})
    periodos = ["2/2026", "1/2026"]
    fonte, validos = rankings.recorte_indicador(df, periodos, ["A"], "ROE")
    assert len(fonte) == 2
    assert validos["ROE"].tolist() == [.25]
    tab = rankings.tabela_indicador(validos, "ROE", periodos)
    assert pd.isna(tab.loc["A", "2/2026"]) and tab.loc["A", "1/2026"] == .25
    assert rankings.recorte_indicador(df, periodos, ["A"], "Ausente")[1].empty


def test_diagnostico_sem_dados_exibe_dataframe_sem_testar_seu_valor_logico(monkeypatch):
    from contextlib import nullcontext

    exibidos = []
    monkeypatch.setattr(rankings.st, "expander", lambda *_a, **_k: nullcontext())
    monkeypatch.setattr(rankings.st, "dataframe", lambda df, **_k: exibidos.append(df))
    diagnostico = pd.DataFrame({"Cache": ["principal"], "Arquivo": ["ausente"]})
    rankings.exibir_diagnostico(diagnostico)
    rankings.exibir_diagnostico(diagnostico.iloc[:0])
    assert len(exibidos) == 1 and exibidos[0].equals(diagnostico)


@pytest.mark.parametrize("indicador,valor,media,esperado", [
    ("ROE Ac. Anualizado (%)", .2, .15, "+5,00 p.p."),
    ("Ativo Total", 120, 100, "+20,00%"),
    ("Ativo Total", 120, 0, "N/D"),
    ("Lucro Líquido Trimestral", 25, -50, "N/D"),
    ("Carteira de Crédito Bruta / PL", 2.5, 3, "-0,50x"),
])
def test_hover_usa_a_mesma_diferenca_do_excel(indicador, valor, media, esperado):
    import app1

    df = pd.DataFrame({"Valor": [valor], "Média do Grupo": [media]})
    comparacao = app1._comparar_media_rankings(df, indicador)
    assert rankings.texto_diferenca_media(comparacao).item() == esperado

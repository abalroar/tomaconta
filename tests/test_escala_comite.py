import pandas as pd
import pytest
import app1


@pytest.mark.parametrize("indicador", ["Índice de Capital Principal (CET1)", "Índice de Basileia Total (%)"])
@pytest.mark.parametrize("valor", [0.01270057, 1.19506, -1.04])
def test_percentual_independe_da_selecao(indicador, valor):
    for valores in [[valor], [valor, .123, .18]]:
        exibido = app1._calcular_valores_display(pd.Series(valores), indicador, app1.get_axis_format(indicador))
        assert exibido.iloc[0] == pytest.approx(valor * 100)
        assert app1._normalizar_indice_para_decimal(pd.Series(valores)).iat[0] == valor

def test_tabela_do_grafico_usa_razao_e_excel_com_mascara():
    from openpyxl import load_workbook
    from tabs import rankings
    indicador = "ROE Ac. Anualizado (%)"
    dados = pd.DataFrame({"Instituição": ["Itaú"], "Período": ["2/2026"],
                          indicador: [0.20665017], "valor_display": [20.665017]})
    tabela = rankings.tabela_indicador(dados, indicador, ["2/2026"])
    assert tabela.at["Itaú", "2/2026"] == pytest.approx(.20665017)
    arquivo = app1._gerar_excel_rankings_dados_puros(
        df_export=dados.rename(columns={indicador: "Valor"}), periodo_ref="2/2026",
        indicador_label=indicador, indicador_col=indicador, bancos_referencia=["Itaú"], df_source=dados)
    celula = load_workbook(arquivo)["ranking"]["C2"]
    assert celula.value == pytest.approx(.20665017)
    assert "%" in celula.number_format

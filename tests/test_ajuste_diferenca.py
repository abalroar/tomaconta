import app1
import pandas as pd
import pytest
from openpyxl import load_workbook


@pytest.mark.parametrize("coluna,valor,media,unidade,esperado", [
    ("ROE Ac. Anualizado (%)", .20, .15, "p.p.", 5),
    ("Ativo Total", 120, 100, "%", .2),
    ("Ativo Total", 120, 0, "%", None),
])
def test_rankings_exporta_distancia_da_media_com_unidade(coluna, valor, media, unidade, esperado):
    df = pd.DataFrame({"Instituição": ["A"], "Período": ["2/2026"], "Valor": [valor],
                       "Média do Grupo": [media], "Diferença vs Média": [valor - media]})
    arq = app1._gerar_excel_rankings_dados_puros(df_export=df, indicador_label=coluna, indicador_col=coluna,
                                                 bancos_referencia=["A"], periodo_ref="2/2026", df_source=df.assign(**{coluna: valor}))
    aba = load_workbook(arq)["ranking"]
    assert aba["E1"].value == f"Diferença vs Média ({unidade})"
    assert aba["E2"].value == pytest.approx(esperado) if esperado is not None else aba["E2"].value is None

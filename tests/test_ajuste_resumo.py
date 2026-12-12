import app1
import pandas as pd


def test_ranking_enxuto_nao_soma_junho_ao_acumulado_ja_tratado(monkeypatch):
    df = pd.DataFrame({"Instituição": ["A", "A"], "Período": ["2/2026", "3/2026"],
                       "Lucro Líquido": [10, 3], "Lucro Líquido Acumulado YTD": [10, 13]})
    monkeypatch.setattr(app1, "_get_rankings_principal_slice_df", lambda *args: df.filter(items=args[-1]))
    monkeypatch.setattr(app1, "_normalizar_instituicoes_rankings_leve", lambda x: x)
    out = app1._get_rankings_lucro_ytd_df("ja-tratado", ())
    assert list(out["Lucro Líquido Acumulado YTD"]) == [10, 13]

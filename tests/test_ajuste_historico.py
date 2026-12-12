import app1
import pandas as pd
import pytest


def test_evolucao_e_memoria_de_rankings_incluem_dezembro_com_nome_antigo(monkeypatch):
    df = pd.DataFrame({"Período": ["4/2025", "4/2025", "1/2026"],
                       "Instituição": ["A", "B", "A"], "CodInst": ["C1", "C2", "C2"],
                       "Patrimônio Líquido": [100, 200, 300], "Lucro Líquido Acumulado YTD": [0, 0, 10]})
    base = {p: q.copy() for p, q in df.groupby("Período")}
    monkeypatch.setattr(app1, "_carregar_dados_periodos_preparados", lambda *_: base)
    out = app1._get_evolucao_instituicao_base_df("nome-antigo", (), "A", tuple(base))
    assert list(out["Instituição"]) == ["A", "A"]
    assert out.loc[out["Período"].eq("1/2026"), "ROE Ac. Anualizado (%)"].item() == pytest.approx(.16)
    memoria = app1._build_memoria_calculo_roe_ac_rankings(df, ["A"], ["1/2026"])
    assert memoria.loc[memoria.ordem.eq(5), "valor"].item() == 200

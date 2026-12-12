import app1
import pandas as pd


def test_roe_nao_mistura_pl_apos_troca_de_codigo():
    base = pd.DataFrame({"Período": ["4/2025", "1/2026"], "Instituição": ["A", "A"],
                         "CodInst": ["A1", "A2"], "Patrimônio Líquido": [90., 110.]})
    assert pd.isna(app1._base_roe(base).loc[1, "pl_dez_ant"])

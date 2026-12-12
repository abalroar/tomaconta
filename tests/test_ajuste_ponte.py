import app1
import pandas as pd


def test_roe_preserva_ponte_nominal_unica_no_legado():
    df = pd.DataFrame({"Instituição": ["A", "A"], "CodInst": [None, "C1"],
                       "Patrimônio Líquido": [100., 120.], "Período": ["4/2024", "4/2025"]})
    assert app1._base_roe(df).loc[1, "pl_dez_ant"] == 100
    assert app1._pl_abertura_roe(df.iloc[1:], df.iloc[:1]).item() == 100
    ambiguo = pd.concat([df, df.iloc[1:].assign(CodInst="C2")], ignore_index=True)
    assert app1._base_roe(ambiguo).pl_dez_ant.isna().all()

from io import BytesIO

import pandas as pd
from openpyxl import load_workbook

from tabs.liquidez_solvencia import dados_da_consulta, excel
from tabs.mercado_credito import _filter_period_range
from utils.sgs_credit_analytics import to_wide


def test_janela_acompanha_fechamento_do_trimestre_e_varia_so_contra_periodo_contiguo():
    bruto = pd.DataFrame([
        ("2025-10-01", "il_bancario", 2.5), ("2026-04-01", "il_bancario", 2.38),
        ("2026-01-01", "lcr_s1", 194.3), ("2026-04-01", "lcr_s1", 197.3),
        ("2026-05-01", "basileia_sfn", 17.0), ("2026-06-01", "basileia_sfn", 17.2),
    ], columns=["data", "serie", "valor"])
    wide = to_wide(bruto)
    maio = pd.Timestamp("2026-05-01")
    posicao, _ = dados_da_consulta(_filter_period_range(wide, maio, maio))
    assert posicao.set_index("Indicador").loc["IL", "Competência"] == "N/D"
    junho = pd.Timestamp("2026-06-01")
    posicao, historico = dados_da_consulta(_filter_period_range(wide, junho, junho))
    p = posicao.set_index("Indicador")
    assert p.loc["IL", "Competência"] == "2T26"
    assert p.loc["IL", "Valor"] == 2.38
    assert pd.isna(p.loc["IL", "Variação"])
    assert p.loc["LCR", "Variação"] == 3
    assert round(p.loc["Basileia", "Variação"], 2) == 0.2
    assert pd.isna(p.loc["NSFR", "Valor"])
    assert len(historico) == 3
    wb = load_workbook(BytesIO(excel(posicao, historico)), read_only=True, data_only=True)
    assert wb.sheetnames == ["Posição", "Histórico", "Fontes"]
    rows = list(wb["Histórico"].values)
    assert all(r[-1] == pd.Timestamp("2026-06-30") for r in rows[1:])
    assert next(r for r in rows if r[0] == "LCR")[6] == 197.3

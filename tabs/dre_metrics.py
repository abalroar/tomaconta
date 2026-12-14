"""Variação anual e memória de cálculo comuns às duas tabelas de DRE."""
from math import isclose

import pandas as pd

from utils.ifdata_cache.derived_metrics import METRIC_DESP_CAPT, METRIC_PDD_INTERMED, memoria_derivadas_dre
from utils.periodos import ano_mes


FUNDING_DESCRIPTION = (
    "A despesa de captação acumulada no ano (Rel. 4) é anualizada por 12 ÷ meses decorridos "
    "e dividida pela média dos saldos de Captações (Rel. 1) disponíveis no ano até a competência."
)


def compute_yoy(df: pd.DataFrame) -> pd.DataFrame:
    """Uma base anterior nula ou negativa não admite seta de variação percentual."""
    out = df.copy()
    if out.empty:
        return out
    out["ytd"] = pd.to_numeric(out["ytd"], errors="coerce")
    keys = ["Instituicao", "Label", "mes", "ano"]
    prev = out[keys + ["ytd"]].rename(columns={"ytd": "ytd_prev"})
    prev["ano"] += 1
    out = out.merge(prev, on=keys, how="left")
    anterior = out.pop("ytd_prev")
    out["yoy"] = out["ytd"] / anterior.where(anterior > 0) - 1
    return out


def derived_tooltips(dre, principal, cells, number, percent, funding_label=METRIC_DESP_CAPT):
    """Mostra o cálculo apenas quando ele reconcilia com a célula do cache derivado."""
    if dre.empty or principal.empty or cells.empty:
        return {}
    try:
        components = memoria_derivadas_dre(dre, principal)
    except ValueError:
        return {}
    by_period = components.drop_duplicates("Período", keep=False).set_index("Período")
    tips = {}
    for cell in cells.itertuples():
        if cell.Label not in (funding_label, METRIC_PDD_INTERMED) or cell.Periodo not in by_period.index:
            continue
        row = by_period.loc[cell.Periodo]
        year, month = ano_mes(cell.Periodo)
        if not month or pd.isna(cell.ytd):
            continue
        lines = [f"Memória de cálculo · {month:02d}/{year}"]
        if month > 6:
            lines.append(f"Fluxos YTD = junho de {year} + acumulado do segundo semestre")
        if cell.Label == funding_label:
            numerator, denominator = row.despesa_anual, row.media_captacoes
            lines.extend([
                f"Despesa de captação YTD anualizada = {number(row.despesa_ytd)} × 12/{month} = {number(numerator)}",
                f"Média YTD de Captações = {number(denominator)}",
            ])
        else:
            numerator, denominator = row.pdd_anual, row.intermed_anual
            lines.extend([
                f"Despesa de PDD YTD anualizada = {number(row.pdd_ytd)} × 12/{month} = {number(numerator)}",
                f"Intermediação bruta YTD anualizada = {number(row.intermed_ytd)} × 12/{month} = {number(denominator)}",
            ])
        # O cache de métricas persiste o resultado em float32.
        if (pd.isna(numerator) or pd.isna(denominator) or denominator == 0
                or not isclose(numerator / denominator, cell.ytd, rel_tol=1e-6)):
            tips[cell.Label, cell.PeriodoExib] = "O valor publicado difere do cálculo com as fontes disponíveis."
            continue
        lines.append(f"{number(numerator)} ÷ {number(denominator)} = {percent(cell.ytd, decimais=2)}")
        tips[cell.Label, cell.PeriodoExib] = "\n".join(lines)
    return tips

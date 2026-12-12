"""Concessões ajustadas publicadas nas tabelas 2 a 5 e no SGS."""
import json
from pathlib import Path

import pandas as pd

from utils.sgs_credit_registry import bcb_series


ARQUIVO = Path(__file__).resolve().parents[1] / "data/bundled/mercado_credito_sgs/concessoes_ajustadas_tabelas.json"
MODALIDADES_SGS = ("concessoes_sa_pj_capital_giro", "concessoes_sa_pf_veiculos", "concessoes_sa_pf_cartao_vista")
# As tabelas 2–5 do BC têm nove colunas identificadas por código, independentemente
# de quais séries estejam habilitadas para consulta no SGS.
COLUNAS_ANEXO = {
    24439: "concessoes_sa_total",
    24440: "concessoes_sa_pj",
    24441: "concessoes_sa_pf",
    24442: "concessoes_sa_livre",
    24443: "concessoes_sa_livre_pj",
    24444: "concessoes_sa_livre_pf",
    24445: "concessoes_sa_direcionado",
    24446: "concessoes_sa_direcionado_pj",
    24447: "concessoes_sa_direcionado_pf",
}


def concessoes_das_tabelas(wide: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Conserva a edição integral do anexo e completa meses fora dela com observações SGS."""
    arquivo = Path(wide.attrs.get("arquivo_concessoes_bc", ARQUIVO))
    registro = {s.code: s.alias for s in bcb_series()}
    colunas = list(COLUNAS_ANEXO.values())
    ausentes = [c for c, alias in COLUNAS_ANEXO.items() if registro.get(c) != alias]
    avisos = []
    if ausentes:
        avisos.append("Sem correspondência no registro SGS para " + ", ".join(map(str, ausentes)) + ".")
    # O SGS expressa o fluxo em R$ milhões. O anexo o expressa em R$ bilhões.
    sgs = wide.reindex(columns=colunas).div(1000)
    for codigo in ausentes:
        sgs[COLUNAS_ANEXO[codigo]] = float("nan")
    sgs = sgs.groupby(pd.DatetimeIndex(sgs.index).to_period("M")).last()

    def apenas_sgs():
        fonte = {"source": "BC · SGS", "source_footer": "BC · SGS", "preservar_lacunas": True}
        if avisos:
            fonte["source_footer"] += " · " + " ".join(avisos)
            fonte["source_note"] = " ".join(avisos)
        return sgs.dropna(how="all").to_timestamp(), fonte

    if not arquivo.is_file():
        return apenas_sgs()
    ficha = json.loads(arquivo.read_text(encoding="utf-8"))
    codigos = ficha["codigos_sgs"]
    divergentes = set(codigos).symmetric_difference(COLUNAS_ANEXO) | {c for c in codigos if codigos.count(c) > 1}
    if divergentes:
        avisos.append("Códigos ausentes, repetidos ou desconhecidos no anexo " + ", ".join(map(str, sorted(divergentes, key=str))) + ".")
    tabela = pd.DataFrame(ficha["dados"], columns=["data", *codigos]).set_index("data")
    tabela = tabela.drop(columns=list(divergentes), errors="ignore").rename(columns=COLUNAS_ANEXO).reindex(columns=colunas)
    tabela.index = pd.PeriodIndex(tabela.index, freq="M")
    if not sgs.empty:
        tabela = tabela.loc[sgs.index.min():sgs.index.max()]
    else:
        tabela = tabela.iloc[:0]
    tabela = tabela.reindex(tabela.index.union(sgs.index))
    usa_tabela = tabela.notna().any().any()
    usa_sgs = (tabela.isna() & sgs.notna()).any().any()
    quadro = tabela.combine_first(sgs).dropna(how="all").astype(float)
    quadro.index = quadro.index.to_timestamp()
    data = pd.Timestamp(ficha["publicado_em"]).strftime("%d/%m/%Y")
    if not usa_tabela:
        return apenas_sgs()
    rotulo = f"BC · tabelas 2 a 5 de {data}"
    complemento = (" · SGS nas lacunas do anexo" if divergentes else " · SGS nos meses fora do anexo") if usa_sgs else ""
    return quadro, {
        "source": rotulo + complemento, "source_provider": "BC/TabelasCredito",
        "source_footer": f"[{rotulo}]({ficha['fonte']})" + complemento,
        "source_note": " ".join(["O BC ajusta cada série separadamente. A soma das aberturas pode diferir do total publicado.", *avisos]),
        "preservar_lacunas": True,
    }

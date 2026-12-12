"""Seguros (SES/Susep): recortes de mercado, grupos econômicos e balanço por companhia.

Os parquets em ``data/bundled/susep`` saem de ``scripts/build_susep.py``, que lê a
BaseCompleta.zip da Susep (580 MB) fora do app. Conceitos:

- prêmio emitido e sinistro ocorrido seguem o conceito vigente desde dez/13, sem VGBL
  e demais planos de acumulação (que ficam em ``premio_emitido_cap``);
- sinistralidade = sinistro ocorrido / prêmio ganho;
- a DRE do balanço vem acumulada no ano; o lucro em 12 meses é desacumulado;
- cobertura de capital = PL ajustado / capital mínimo requerido (CMR).
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

PASTA = Path(__file__).resolve().parents[1] / "data" / "bundled" / "susep"
INICIO_CONCEITO = 201401  # primeiro ano inteiro com prêmio emitido e sinistro ocorrido
GRUPOS_FORA = {"20", "21", "22"}  # aceitações do exterior, sucursal no exterior e EFPC


def carregar(pasta: Path | None = None) -> dict:
    pasta = pasta or PASTA
    dados = {nome: pd.read_parquet(pasta / f"{nome}.parquet") for nome in
             ("seg_mercado_ramo_mensal", "seg_cia_grupo_mensal", "balanco_cia_mensal", "dim_cias", "dim_ramos")}
    dados["meta"] = json.loads((pasta / "meta.json").read_text(encoding="utf-8"))
    return dados


def nome_grupo(rotulo: str) -> str:
    """'05 - Automóvel' → 'Automóvel'."""
    if not isinstance(rotulo, str):
        return rotulo
    nome = rotulo.split("-", 1)[-1].strip()
    return nome.capitalize() if nome.isupper() else nome


def nomes_grupos_ramo(ramos: pd.DataFrame) -> dict[str, str]:
    return {g: nome_grupo(n) for g, n in ramos.drop_duplicates("grupo_ramo")[["grupo_ramo", "nome_grupo_ramo"]].values}


def mes_anterior_ano(aaaamm: int) -> int:
    return aaaamm - 100


def janela_12m(aaaamm: int) -> tuple[int, int]:
    """Primeiro e último AAAAMM dos 12 meses que terminam em ``aaaamm``."""
    ano, mes = divmod(aaaamm, 100)
    mes_ini = mes + 1
    if mes_ini > 12:
        return ano * 100 + 1, aaaamm
    return (ano - 1) * 100 + mes_ini, aaaamm


def _soma_12m(quadro: pd.DataFrame, fim: int, chaves: list[str], colunas: list[str]) -> pd.DataFrame:
    ini, fim = janela_12m(fim)
    recorte = quadro[quadro.damesano.between(ini, fim)]
    return recorte.groupby(chaves)[colunas].sum().astype("float64")


def _sinistralidade(quadro: pd.DataFrame) -> pd.Series:
    return quadro["sinistro_ocorrido"] / quadro["premio_ganho"].where(quadro["premio_ganho"] > 0)


def mercado_por_grupo(mercado: pd.DataFrame, ramos: pd.DataFrame, fim: int) -> pd.DataFrame:
    """Prêmio e sinistralidade em 12 meses por grupo de ramo, com a comparação anual."""
    base = mercado[~mercado.grupo_ramo.isin(GRUPOS_FORA)]
    colunas = ["premio_emitido", "premio_ganho", "sinistro_ocorrido", "premio_emitido_cap"]
    atual = _soma_12m(base, fim, ["grupo_ramo"], colunas)
    anterior = _soma_12m(base, mes_anterior_ano(fim), ["grupo_ramo"], colunas)
    saida = pd.DataFrame({
        "premio": atual["premio_emitido"],
        "variacao": atual["premio_emitido"] / anterior["premio_emitido"].where(anterior["premio_emitido"] > 0) - 1,
        "sinistralidade": _sinistralidade(atual),
        "sinistralidade_anterior": _sinistralidade(anterior),
    })
    saida["participacao"] = saida["premio"] / saida["premio"].sum()
    saida.index = saida.index.map(nomes_grupos_ramo(ramos))
    return saida[saida["premio"] > 0].sort_values("premio", ascending=False)


def totais_12m(mercado: pd.DataFrame, fim: int) -> dict[str, float]:
    base = mercado[~mercado.grupo_ramo.isin(GRUPOS_FORA)]
    colunas = ["premio_emitido", "premio_ganho", "sinistro_ocorrido", "premio_emitido_cap"]
    atual = _soma_12m(base.assign(t=0), fim, ["t"], colunas).iloc[0]
    anterior = _soma_12m(base.assign(t=0), mes_anterior_ano(fim), ["t"], colunas).iloc[0]
    return {
        "premio": atual.premio_emitido, "variacao": atual.premio_emitido / anterior.premio_emitido - 1,
        "sinistralidade": atual.sinistro_ocorrido / atual.premio_ganho,
        "sinistralidade_anterior": anterior.sinistro_ocorrido / anterior.premio_ganho,
        "acumulacao": atual.premio_emitido_cap,
        "acumulacao_variacao": atual.premio_emitido_cap / anterior.premio_emitido_cap - 1,
    }


def serie_12m(mercado: pd.DataFrame, ramos: pd.DataFrame, grupos: list[str], desde: int = 201512) -> dict[str, pd.DataFrame]:
    """Soma móvel de 12 meses do prêmio e sinistralidade em 12 meses, por grupo de ramo (colunas)."""
    base = mercado[(mercado.damesano >= INICIO_CONCEITO) & ~mercado.grupo_ramo.isin(GRUPOS_FORA)].copy()
    nomes = nomes_grupos_ramo(ramos)
    base["grupo"] = base.grupo_ramo.map(nomes)
    mensal = base.groupby(["damesano", "grupo"])[["premio_emitido", "premio_ganho", "sinistro_ocorrido"]].sum()
    mensal = mensal.astype("float64").unstack("grupo").fillna(0.0)
    movel = mensal.rolling(12, min_periods=12).sum()
    total_premio = movel["premio_emitido"].sum(axis=1)
    total_sin = movel["sinistro_ocorrido"].sum(axis=1) / movel["premio_ganho"].sum(axis=1)
    premio = movel["premio_emitido"][grupos].assign(Total=total_premio)
    sinistro = (movel["sinistro_ocorrido"][grupos] / movel["premio_ganho"][grupos].where(movel["premio_ganho"][grupos] > 0))
    sinistro = sinistro.assign(Total=total_sin)
    indice = pd.to_datetime(premio.index.astype(str), format="%Y%m")
    premio.index = sinistro.index = indice
    corte = pd.Timestamp(str(desde)[:4] + "-" + str(desde)[4:] + "-01")
    return {"premio": premio[premio.index >= corte], "sinistralidade": sinistro[sinistro.index >= corte]}


def anual_por_grupo(mercado: pd.DataFrame, ramos: pd.DataFrame, fim: int, anos: int = 5) -> pd.DataFrame:
    """Prêmio emitido por grupo de ramo: anos fechados e os 12 meses até ``fim`` nas colunas."""
    base = mercado[(mercado.damesano >= INICIO_CONCEITO) & ~mercado.grupo_ramo.isin(GRUPOS_FORA)].copy()
    base["ano"] = base.damesano // 100
    ultimo_fechado = fim // 100 - (0 if fim % 100 == 12 else 1)
    escopo = base[base.ano.between(ultimo_fechado - anos + 1, ultimo_fechado)]
    tabela = escopo.pivot_table(index="grupo_ramo", columns="ano", values="premio_emitido", aggfunc="sum")
    tabela.columns = [str(c) for c in tabela.columns]
    if fim % 100 != 12:
        tabela[f"12M até {fim}"] = _soma_12m(base, fim, ["grupo_ramo"], ["premio_emitido"])["premio_emitido"]
    tabela.index = tabela.index.map(nomes_grupos_ramo(ramos))
    tabela = tabela.astype("float64")
    tabela = tabela[tabela.iloc[:, -1] > 0].sort_values(tabela.columns[-1], ascending=False)
    tabela.loc["Total"] = tabela.sum()
    return tabela


def ranking_grupos(cia: pd.DataFrame, cias: pd.DataFrame, fim: int, n: int = 15) -> pd.DataFrame:
    """Grupos econômicos por prêmio emitido em 12 meses."""
    mapa = cias.set_index("coenti")["grupo_ranking"]
    base = cia[~cia.grupo_ramo.isin(GRUPOS_FORA)].assign(grupo=lambda q: q.coenti.map(mapa).fillna(q.coenti))
    colunas = ["premio_emitido", "premio_ganho", "sinistro_ocorrido"]
    atual = _soma_12m(base, fim, ["grupo"], colunas)
    anterior = _soma_12m(base, mes_anterior_ano(fim), ["grupo"], colunas)
    saida = pd.DataFrame({
        "premio": atual.premio_emitido,
        "participacao": atual.premio_emitido / atual.premio_emitido.sum(),
        "variacao": atual.premio_emitido / anterior.premio_emitido.reindex(atual.index).where(lambda s: s > 0) - 1,
        "sinistralidade": _sinistralidade(atual),
    })
    return saida.sort_values("premio", ascending=False).head(n)


def lucro_12m(balanco: pd.DataFrame, fim: int) -> pd.Series:
    """Desacumula a DRE: 12M = acumulado no mês + dezembro anterior − mesmo mês do ano anterior."""
    # Bases antigas podem repetir o mesmo balanço após o cruzamento com a margem.
    por_mes = balanco.groupby(["coenti", "damesano"])["lucro_liquido"]
    lucro = por_mes.first().where(por_mes.nunique() == 1).unstack("damesano")
    if fim % 100 == 12:
        return lucro.get(fim, pd.Series(dtype=float))
    dez = (fim // 100 - 1) * 100 + 12
    partes = [lucro.get(p) for p in (fim, dez, mes_anterior_ano(fim))]
    if any(p is None for p in partes):
        return pd.Series(dtype=float)
    return partes[0] + partes[1] - partes[2]


def ranking_balanco(balanco: pd.DataFrame, cias: pd.DataFrame, fim: int, n: int = 15) -> pd.DataFrame:
    """Companhias por ativo total no mês, com provisões, PL, lucro em 12 meses e cobertura do CMR."""
    mes = balanco[balanco.damesano == fim].set_index("coenti").astype({"ativo_total": "float64"})
    nomes = cias.set_index("coenti")["noenti"]
    saida = pd.DataFrame({
        "companhia": [nomes.get(c, c) for c in mes.index],
        "ativo": mes.ativo_total.values,
        "provisoes": mes.pt_total.astype("float64").values,
        "pl": mes.pl.astype("float64").values,
        "lucro_12m": lucro_12m(balanco, fim).reindex(mes.index).astype("float64").values,
        "cobertura_cmr": (mes.pl_ajustado.astype("float64") / mes.cmr.astype("float64").where(mes.cmr > 0)).values,
    }, index=mes.index)
    return saida.sort_values("ativo", ascending=False).head(n)


def competencia(aaaamm: int) -> str:
    meses = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")
    return f"{meses[aaaamm % 100 - 1]}/{str(aaaamm // 100)[2:]}"

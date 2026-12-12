"""Gera um recorte compacto (parquet) da base SES/SUSEP para um módulo leve de seguros.

Uso:
    python -I build_susep.py <caminho/BaseCompleta.zip> <dir_saida> [--desde 201401]

Fonte: https://www2.susep.gov.br/download/estatisticas/BaseCompleta.zip
(link "Base de Dados do SES" em https://www2.susep.gov.br/menuestatistica/ses/principal.aspx).

Lê o zip em streaming (sem extrair), nunca carrega SES_Balanco inteiro (753 MB):
filtra por chunks só os campos de balanço usados. Pico de memória ~1 GB por causa de
Ses_seguros (1,8 mi linhas); no app só os parquets são lidos.

Saídas (valores em R$ correntes, float32 nas tabelas por companhia):
  seg_mercado_ramo_mensal.parquet  mercado inteiro por mês x ramo (histórico completo desde 2000-09)
  seg_cia_grupo_mensal.parquet     companhia x mês x grupo de ramo (a partir de --desde)
  balanco_cia_mensal.parquet       ativo, PL, provisões técnicas, lucro, PLA/CMR por companhia x mês (a partir de --desde)
                                   ATENÇÃO: campos de DRE (lucro_liquido, premios_ganhos_dre, resultado_financeiro)
                                   são acumulados no ano; para 12m: dez(ano-1) - mes(ano-1) + mes(ano).
  dim_cias.parquet                 coenti, nome, grupo econômico mais recente
  dim_ramos.parquet                coramo, nome, grupo de ramo
  meta.json                        competência final, data de geração, contagens
"""
from __future__ import annotations

import argparse
import io
import json
import sys
import zipfile
from pathlib import Path

import pandas as pd

# ---------------------------------------------------------------- campos de balanço (Ses_campos.nuitem)
# Estrutura FIP vigente (22A ativo, 22P passivo, 23 DRE). Provisões técnicas aparecem em
# circulante e não circulante; somamos os dois.
CAMPOS_BALANCO = {
    1039: "ativo_total",
    1600: "passivo_total",
    3333: "pl",
    # provisões técnicas - circulante / não circulante
    3228: "pt_seguros", 3291: "pt_seguros",
    3251: "pt_previdencia", 3306: "pt_previdencia",
    3268: "pt_capitalizacao", 3319: "pt_capitalizacao",
    6100: "pt_resseguro", 6125: "pt_resseguro",
    13740: "pt_sspe", 13745: "pt_sspe",
    # DRE (acumulado no ano)
    4027: "premios_ganhos_dre",
    6322: "resultado_financeiro",
    518: "lucro_liquido",
}
QUADROS_VALIDOS = {"22A", "22P", "23"}

METRICAS_SEGUROS = {
    "premio_emitido2": "premio_emitido",        # Prêmios emitidos (bruto de resseguro), conceito pós-12/2013
    "premio_direto": "premio_direto",           # Prêmio direto (série longa, desde 1995)
    "premio_emitido_cap": "premio_emitido_cap",  # VGBL/dotais em regime de capitalização (acumulação)
    "premio_ganho": "premio_ganho",
    "sinistro_ocorrido": "sinistro_ocorrido",   # conceito pós-12/2013
    "sinistro_direto": "sinistro_direto",       # conceito antigo (até 2013)
    "desp_com": "despesa_comercial",
    "despesa_resseguros": "despesa_resseguro",
    "receita_resseguro": "receita_resseguro",
}


def _texto(z: zipfile.ZipFile, nome: str) -> io.StringIO:
    """Arquivos pequenos de cadastro: alguns vêm em UTF-8, outros em cp1252."""
    raw = z.read(nome)
    try:
        return io.StringIO(raw.decode("utf-8"))
    except UnicodeDecodeError:
        return io.StringIO(raw.decode("cp1252"))


def _membro(z: zipfile.ZipFile, nome: str) -> str:
    """Nomes no zip variam de caixa entre versões (SES_Balanco.csv vs Ses_balanco.csv)."""
    mapa = {n.lower(): n for n in z.namelist()}
    return mapa[nome.lower()]


def dims(z: zipfile.ZipFile) -> tuple[pd.DataFrame, pd.DataFrame]:
    cias = pd.read_csv(_texto(z, _membro(z, "Ses_cias.csv")), sep=";", dtype=str)
    cias = cias.rename(columns=str.lower)[["coenti", "noenti"]]
    cias["coenti"] = cias["coenti"].str.strip()
    cias["noenti"] = cias["noenti"].str.strip()

    ge = pd.read_csv(_texto(z, _membro(z, "Ses_grupos_economicos.csv")), sep=";", dtype=str)
    ge = ge.rename(columns=str.lower)
    for c in ge.columns:
        ge[c] = ge[c].str.strip()
    ge["damesano"] = pd.to_numeric(ge["damesano"], errors="coerce")
    ge = ge.dropna(subset=["damesano", "coenti"])
    ge["damesano"] = ge["damesano"].astype(int)
    ge = ge.sort_values("damesano").drop_duplicates("coenti", keep="last")
    cias = cias.merge(ge[["coenti", "cogrupo", "nogrupo", "damesano"]].rename(columns={"damesano": "grupo_ref"}),
                      on="coenti", how="left")
    # "INDEPENDENTE" / "OUTROS GRUPOS" não são grupos de fato: no ranking por grupo a cia vale por si.
    sem_grupo = cias["nogrupo"].isna() | cias["nogrupo"].str.upper().isin(["INDEPENDENTE", "OUTROS GRUPOS"])
    cias["grupo_ranking"] = cias["nogrupo"].where(~sem_grupo, cias["noenti"])

    ramos = pd.read_csv(_texto(z, _membro(z, "Ses_ramos.csv")), sep=";", dtype=str)
    ramos = ramos.rename(columns=str.lower)
    ramos["coramo"] = ramos["coramo"].str.strip()
    ramos["noramo"] = ramos["noramo"].str.strip()
    gr = pd.read_csv(_texto(z, _membro(z, "ses_gruposramos.csv")), sep=";", dtype=str).rename(columns=str.lower)
    gr = gr.rename(columns={"gracodigo": "grupo_ramo", "granome": "nome_grupo_ramo"})[["grupo_ramo", "nome_grupo_ramo"]]
    ramos["grupo_ramo"] = ramos["coramo"].str[:2]
    ramos = ramos.merge(gr, on="grupo_ramo", how="left")
    return cias, ramos


def seguros(z: zipfile.ZipFile, desde: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    usecols = ["damesano", "coenti", "coramo", *METRICAS_SEGUROS]
    df = pd.read_csv(z.open(_membro(z, "Ses_seguros.csv")), sep=";", decimal=",", usecols=usecols,
                     dtype={"damesano": "int32", "coenti": "string", "coramo": "string",
                            **{c: "float64" for c in METRICAS_SEGUROS}})
    df = df.rename(columns=METRICAS_SEGUROS)
    df["coenti"] = df["coenti"].str.strip()
    df["coramo"] = df["coramo"].str.strip()
    # Códigos de ramo com 2 dígitos só existem até 2000-08 (plano de ramos antigo): descartados.
    df = df[df["coramo"].str.len() == 4]
    df["grupo_ramo"] = df["coramo"].str[:2]
    met = list(METRICAS_SEGUROS.values())

    mercado = df.groupby(["damesano", "coramo"], as_index=False)[met].sum()
    mercado["grupo_ramo"] = mercado["coramo"].str[:2]
    mercado[met] = mercado[met].astype("float32")  # erro ~R$ 1 mil em R$ 20 bi; converta p/ float64 antes de somar

    # Por companhia só os conceitos pós-12/2013 (premio_direto/sinistro_direto ficam na série de mercado).
    met_cia = [c for c in met if c not in ("premio_direto", "sinistro_direto")]
    cia = df[df["damesano"] >= desde].groupby(["damesano", "coenti", "grupo_ramo"], as_index=False)[met_cia].sum()
    cia = cia[(cia[met_cia].abs().sum(axis=1)) > 0]
    cia[met_cia] = cia[met_cia].astype("float32")
    return mercado, cia


def conciliar_margens(plm: pd.DataFrame) -> pd.DataFrame:
    """Preserva por campo os valores em que os registros da mesma competência concordam."""
    grupos = plm.groupby(["damesano", "coenti"], sort=False)
    return grupos.first().where(grupos.nunique() == 1).reset_index()


def balanco(z: zipfile.ZipFile, desde: int) -> pd.DataFrame:
    partes = []
    leitor = pd.read_csv(z.open(_membro(z, "SES_Balanco.csv")), sep=";", decimal=",",
                         usecols=["coenti", "damesano", "cmpid", "valor", "quadro"],
                         dtype={"coenti": "string", "damesano": "int32", "cmpid": "int32",
                                "valor": "float64", "quadro": "string"},
                         chunksize=2_000_000)
    for ch in leitor:
        ch = ch[(ch["damesano"] >= desde) & ch["cmpid"].isin(CAMPOS_BALANCO.keys())]
        if len(ch):
            partes.append(ch)
    b = pd.concat(partes, ignore_index=True)
    b["quadro"] = b["quadro"].str.strip()
    b = b[b["quadro"].isin(QUADROS_VALIDOS)]
    b["coenti"] = b["coenti"].str.strip()
    b["campo"] = b["cmpid"].map(CAMPOS_BALANCO)
    w = b.pivot_table(index=["damesano", "coenti"], columns="campo", values="valor", aggfunc="sum").reset_index()
    pt = [c for c in ["pt_seguros", "pt_previdencia", "pt_capitalizacao", "pt_resseguro", "pt_sspe"] if c in w]
    w["pt_total"] = w[pt].sum(axis=1, min_count=1)

    plm = pd.read_csv(z.open(_membro(z, "Ses_pl_margem.csv")), sep=";", decimal=",",
                      dtype={"coenti": "string", "damesano": "int32"})
    plm = plm.rename(columns=str.lower)
    plm["coenti"] = plm["coenti"].str.strip()
    keep = [c for c in ["plajustado", "margem", "cmr"] if c in plm]
    plm = plm[plm["damesano"] >= desde][["damesano", "coenti", *keep]].rename(columns={"plajustado": "pl_ajustado"})
    w = w.merge(conciliar_margens(plm), on=["damesano", "coenti"], how="left", validate="one_to_one")
    num = [c for c in w.columns if c not in ("damesano", "coenti")]
    w[num] = w[num].astype("float32")
    return w


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("zip")
    ap.add_argument("saida")
    ap.add_argument("--desde", type=int, default=201401, help="AAAAMM inicial das tabelas por companhia")
    a = ap.parse_args(argv)
    out = Path(a.saida)
    out.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(a.zip) as z:
        comp_final = pd.read_csv(_texto(z, _membro(z, "Ses_diversos.csv")), sep=";", dtype=str)
        comp_final = int(comp_final.iloc[0, 1].strip())
        cias, ramos = dims(z)
        mercado, cia = seguros(z, a.desde)
        bal = balanco(z, a.desde)

    kw = dict(index=False, compression="zstd")
    mercado.to_parquet(out / "seg_mercado_ramo_mensal.parquet", **kw)
    cia.to_parquet(out / "seg_cia_grupo_mensal.parquet", **kw)
    bal.to_parquet(out / "balanco_cia_mensal.parquet", **kw)
    cias.to_parquet(out / "dim_cias.parquet", **kw)
    ramos.to_parquet(out / "dim_ramos.parquet", **kw)
    meta = {
        "fonte": "https://www2.susep.gov.br/download/estatisticas/BaseCompleta.zip",
        "competencia_final": comp_final,
        "desde_cia": a.desde,
        "linhas": {"mercado": len(mercado), "cia": len(cia), "balanco": len(bal),
                   "cias": len(cias), "ramos": len(ramos)},
        "periodo_mercado": [int(mercado.damesano.min()), int(mercado.damesano.max())],
    }
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

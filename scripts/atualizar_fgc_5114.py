"""Atualiza data/bundled/fgc_5114/insumos.json (tela FGC · Res. 5.114).

- Passivo individual do IF.data (Olinda, TipoInstituicao=3, Relatorio=3), por código de
  conta: o layout muda em mar/25 e a letra do PL muda de (i) para (j), então a coluna
  não pode ser escolhida pelo rótulo.
- AR e VR reportados vêm do cache do balancete 4010 (data/bundled/cosif_4010), nos meses
  de fim de trimestre a partir de jun/26.

Uso: .venv/bin/python scripts/atualizar_fgc_5114.py [--ate 202609]
A lista de instituições e o trimestre de entrada de cada uma ficam no próprio JSON.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date
from pathlib import Path
from urllib.parse import quote

import pandas as pd
import requests

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from utils.fgc_5114 import (ARQUIVO, CONTAS_4010, CONTAS_IFDATA, DATA_BASE_INICIAL, INICIO_4010,  # noqa: E402
                            anomes, trimestres)

OLINDA = ("https://olinda.bcb.gov.br/olinda/servico/IFDATA/versao/v1/odata/IfDataValores("
          "AnoMes=@AnoMes,TipoInstituicao=@TipoInstituicao,Relatorio=@Relatorio)")


def _passivo_trimestre(aaaamm: str, ids: set[str]) -> dict[str, dict[str, float]]:
    novo = aaaamm >= "202503"
    conta_para_var = {contas[1 if novo else 0]: var for var, contas in CONTAS_IFDATA.items()}
    filtro = " or ".join(f"Conta eq '{c}'" for c in conta_para_var)
    # O Olinda recusa @ e $ codificados: a query vai montada à mão.
    url = (f"{OLINDA}?@AnoMes={aaaamm}&@TipoInstituicao=3&@Relatorio='3'"
           f"&$filter={quote(filtro)}&$format=json&$top=100000")
    for tentativa in range(4):
        try:
            resposta = requests.get(url, timeout=180)
            resposta.raise_for_status()
            valores = resposta.json().get("value", [])
            break
        except requests.RequestException:
            if tentativa == 3:
                raise
            time.sleep(2 ** tentativa)
    saida: dict[str, dict[str, float]] = {}
    for item in valores:
        cod = str(item["CodInst"]).zfill(8)
        if cod in ids and item["Conta"] in conta_para_var:
            linha = saida.setdefault(cod, {})
            if pd.notna(item.get("Saldo")) and item["Saldo"] != "":
                linha[conta_para_var[item["Conta"]]] = float(item["Saldo"])
    return saida


def _r4010(ids: set[str], meses: list[str]) -> dict[str, dict[str, float]]:
    caminho = RAIZ / "data" / "bundled" / "cosif_4010" / "dados.parquet"
    if not caminho.exists():
        return {}
    quadro = pd.read_parquet(caminho, columns=["DATA_BASE", "CNPJ", "CONTA", "SALDO"],
                             filters=[("CONTA", "in", list(CONTAS_4010.values())),
                                      ("DATA_BASE", "in", meses)])
    var = {conta: nome for nome, conta in CONTAS_4010.items()}
    saida: dict[str, dict[str, float]] = {}
    for linha in quadro.itertuples(index=False):
        if linha.CNPJ in ids:
            saida.setdefault(f"{linha.CNPJ}|{linha.DATA_BASE}", {})[var[linha.CONTA]] = float(linha.SALDO)
    return saida


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ate", help="último AAAAMM a tentar (padrão: trimestre corrente)")
    args = parser.parse_args()
    insumos = json.loads(ARQUIVO.read_text(encoding="utf-8"))
    ids = {inst["id_if"] for inst in insumos["instituicoes"]}
    hoje = date.today()
    limite = args.ate or f"{hoje.year}{hoje.month:02d}"
    datas = [t for t in trimestres(DATA_BASE_INICIAL, "2099-12-31") if anomes(t) <= limite]
    passivo = dict(insumos.get("passivo", {}))
    for t in datas:
        bloco = _passivo_trimestre(anomes(t), ids)
        if not bloco:
            print(f"{t}: IF.data ainda sem Passivo individual; parando aqui")
            break
        for cod, valores in bloco.items():
            passivo[f"{cod}|{anomes(t)}"] = valores
        print(f"{t}: {len(bloco)} instituições")
    meses_4010 = [anomes(t) for t in datas if t >= INICIO_4010]
    insumos["passivo"] = dict(sorted(passivo.items()))
    insumos["r4010"] = dict(sorted(_r4010(ids, meses_4010).items()))
    insumos["meta"]["atualizado_em"] = hoje.isoformat()
    ARQUIVO.write_text(json.dumps(insumos, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(insumos['passivo'])} pares IF × trimestre; {len(insumos['r4010'])} com 4010")


if __name__ == "__main__":
    main()

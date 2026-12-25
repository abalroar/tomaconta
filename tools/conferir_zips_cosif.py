#!/usr/bin/env python3
"""Compara cada ZIP mensal do COSIF no BCB com a base e grava utils/ifdata_cache/cosif_zips_conferidos.json."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
import zipfile

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils.ifdata_cache.bloprudencial import FILE_SUFFIX, build_bloprudencial_url, load_bloprudencial_df  # noqa: E402
from utils.ifdata_cache.bloprudencial_cache import BloprudencialCache  # noqa: E402
from utils.ifdata_cache.cosif_zips import CONFERIDOS_PATH, assinatura, pares_da_base, pares_do_zip  # noqa: E402


def baixar(mes: str) -> requests.Response:
    for espera in (0, 2, 5, 10):
        time.sleep(espera)
        resposta = requests.get(build_bloprudencial_url(mes), timeout=120)
        if resposta.ok and zipfile.is_zipfile(io.BytesIO(resposta.content)):
            return resposta
    raise SystemExit(f"O BCB não devolveu o ZIP de {mes}")


def main() -> None:
    saida = {}
    for mes, base in sorted(pares_da_base(BloprudencialCache(ROOT).arquivo_dados).items()):
        resposta = baixar(mes)
        with TemporaryDirectory() as pasta:
            cache_dir = Path(pasta) / "data/cache/bcb_bloprudencial"
            destino = cache_dir / "zips" / f"{mes}{FILE_SUFFIX}"
            destino.parent.mkdir(parents=True)
            destino.write_bytes(resposta.content)
            extras = pares_do_zip(load_bloprudencial_df(mes, cache_dir=cache_dir)) - base
        saida[mes] = {"etag": resposta.headers.get("ETag", ""), "sha256": hashlib.sha256(resposta.content).hexdigest(),
                      "base": assinatura(base), "so_no_zip": sorted(f"{d}:{c}" for d, c in extras)}
        print(mes, "contas só no ZIP:", len(extras))
    CONFERIDOS_PATH.write_text(json.dumps(saida, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

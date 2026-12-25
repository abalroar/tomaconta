"""Lista e baixa os arquivos de RI direto das APIs públicas das plataformas de RI (sem navegador, sem LLM).

Cada banco declara em config/fontes.yaml a plataforma do seu site e as categorias que interessam:
  mz            MZ Group (Itaú, Bradesco, Santander, BB, Caixa, Nubank): POST apicatalog.mziq.com
  solutions_ir  Solutions IR (BTG Pactual): GET api.solutions-ir.com
As duas devolvem o mesmo formato de documento, então o resto do robô não sabe de qual site veio o arquivo.

Uso:
    python -m grandes_bancos.gdes.fetch listar  [--ano 2026] [--bancos itau,btg]
    python -m grandes_bancos.gdes.fetch baixar  [--periodo 3T26] [--tipos series,release,apresentacao]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

import requests
import yaml
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .caminhos import CFG, RAIZ, RAW
UA = "gdes-bancos/0.2 (+python-requests)"
EXT = {
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.ms-excel": ".xls",
    "application/vnd.ms-excel.sheet.macroenabled.12": ".xlsm",
    "application/pdf": ".pdf",
    "application/zip": ".zip",
}


def _sessao() -> requests.Session:
    """Três tentativas com espera crescente para erro de rede e 5xx. Respeita HTTPS_PROXY (rede corporativa)."""
    s = requests.Session()
    s.headers["User-Agent"] = UA
    retry = Retry(total=3, backoff_factor=2, status_forcelist=(429, 500, 502, 503, 504), allowed_methods=("GET", "POST"))
    s.mount("https://", HTTPAdapter(max_retries=retry))
    return s


SESSAO = _sessao()
# A tela consulta a listagem enquanto abre: uma tentativa e prazo curto (conectar, responder). O robô usa SESSAO.
SESSAO_TELA = requests.Session()
SESSAO_TELA.headers["User-Agent"] = UA
PRAZO_TELA = (3, 8)


def fontes() -> dict:
    return yaml.safe_load((CFG / "fontes.yaml").read_text())["bancos"]


# ---------------------------------------------------------------- plataformas
def _mz(banco: str, cfg: dict, ano: int, sessao: requests.Session, prazo) -> list[dict]:
    por_cat = {v: k for k, v in cfg["categorias"].items()}
    r = sessao.post(f"https://apicatalog.mziq.com/filemanager/company/{cfg['mz_id']}/filter/categories/year/meta",
                    json={"year": ano, "categories": list(por_cat), "language": cfg.get("idioma", "pt_BR"), "published": True},
                    timeout=prazo)
    r.raise_for_status()
    return [{"banco": banco, "tipo": por_cat[d["internal_name"]], "periodo": f"{d['file_quarter']}T{str(d['file_year'])[2:]}",
             "titulo": (d.get("file_title") or "").strip(), "data": (d.get("file_date") or "")[:10], "url": d["file_url"]}
            for d in r.json()["data"]["document_metas"]]


_RX_TRI_TITULO = re.compile(r"\b([1-4])\s*[QT]\s*(\d{2}|\d{4})\b", re.IGNORECASE)


def _solutions_ir(banco: str, cfg: dict, ano: int, sessao: requests.Session, prazo) -> list[dict]:
    """O filtro de ano da API é o parâmetro `date` (qualquer dia do ano). O trimestre sai do título ('3Q26 Spreadsheets'):
    a data de referência às vezes vem errada (o 1Q26 do BTG está com 02/03/2026)."""
    por_cat = {v: k for k, v in cfg["categorias"].items()}
    r = sessao.get(f"https://api.solutions-ir.com/v2/files/{cfg['empresa_id']}",
                   params={"language": cfg.get("idioma", "en"), "categories": ",".join(por_cat), "date": f"{ano}-12-01"}, timeout=prazo)
    r.raise_for_status()
    docs = []
    for cat, itens in (r.json().get("categories") or {}).items():
        for d in itens:
            m = _RX_TRI_TITULO.search(d.get("title") or "")
            if not m:
                continue
            docs.append({"banco": banco, "tipo": por_cat[cat], "periodo": f"{m[1]}T{m[2][-2:]}", "titulo": d["title"].strip(),
                         "data": (d.get("deliveryDate") or d.get("createdAt") or "")[:10], "url": d["url"]})
    return docs


PLATAFORMAS = {"mz": _mz, "solutions_ir": _solutions_ir}


def listar(banco: str, ano: int, *, tela: bool = False) -> list[dict]:
    """Documentos publicados por um banco num ano, já com tipo e período, no mesmo formato para toda plataforma."""
    cfg = fontes()[banco]
    return PLATAFORMAS[cfg.get("plataforma", "mz")](
        banco, cfg, ano, SESSAO_TELA if tela else SESSAO, PRAZO_TELA if tela else 60)


# ---------------------------------------------------------------- download
def _meta(pasta: Path, tipo: str) -> dict | None:
    m = pasta / f"{tipo}.meta.json"
    return json.loads(m.read_text()) if m.exists() else None


def precisa_baixar(doc: dict) -> str | None:
    """None = já temos este arquivo. 'novo' = nunca baixado. 'republicado' = o banco trocou o arquivo do trimestre
    (link ou data diferente do que baixamos): baixa de novo e guarda o anterior no histórico do meta."""
    pasta = RAW / doc["banco"] / doc["periodo"]
    if not list(pasta.glob(f"{doc['tipo']}.*")):
        return "novo"
    meta = _meta(pasta, doc["tipo"])
    if meta and (meta.get("url") != doc["url"] or (doc["data"] and meta.get("data") and meta["data"] != doc["data"])):
        return "republicado"
    return None


def baixar(doc: dict, forcar: bool = False) -> Path:
    pasta = RAW / doc["banco"] / doc["periodo"]
    pasta.mkdir(parents=True, exist_ok=True)
    existentes = [p for p in pasta.glob(f"{doc['tipo']}.*") if p.suffix != ".json" and not p.name.endswith(".txt")]
    if existentes and not forcar and precisa_baixar(doc) is None:
        return existentes[0]
    r = SESSAO.get(doc["url"], timeout=180)
    r.raise_for_status()
    ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
    ext = EXT.get(ctype)
    if not ext:
        m = re.search(r'filename="?[^";]*(\.[A-Za-z0-9]{3,4})"?', r.headers.get("content-disposition", "")) or \
            re.search(r"(\.(?:xlsx|xlsm|xls|pdf|zip))(?:\?|$)", doc["url"], re.IGNORECASE)
        ext = m.group(1).lower() if m else ".bin"
    anterior = _meta(pasta, doc["tipo"])
    sha = hashlib.sha256(r.content).hexdigest()
    for p in pasta.glob(f"{doc['tipo']}.*"):            # tira a versão anterior e o texto de PDF em cache dela
        if p.suffix != ".json":
            p.unlink()
    destino = pasta / f"{doc['tipo']}{ext}"
    destino.write_bytes(r.content)
    historico = (anterior or {}).get("historico", [])
    if anterior and anterior.get("sha256") != sha:
        historico.append({k: anterior.get(k) for k in ("data", "url", "sha256")})
    meta = dict(doc, arquivo=destino.name, sha256=sha, bytes=len(r.content), historico=historico)
    (pasta / f"{doc['tipo']}.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    return destino


def _rel(p: Path) -> Path:
    try:
        return p.relative_to(RAIZ)
    except ValueError:
        return p


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("acao", choices=["listar", "baixar"])
    p.add_argument("--ano", type=int, action="append")
    p.add_argument("--periodo", action="append", help="ex.: 3T26 (pode repetir)")
    p.add_argument("--tipos", default="series")
    p.add_argument("--bancos", default=",".join(fontes()))
    a = p.parse_args()
    anos = a.ano or sorted({2000 + int(x[-2:]) for x in a.periodo}) if (a.ano or a.periodo) else [2026]
    tipos = set(a.tipos.split(","))
    for banco in a.bancos.split(","):
        for ano in anos:
            for d in listar(banco, ano):
                if a.periodo and d["periodo"] not in a.periodo:
                    continue
                if a.acao == "listar":
                    print(f"{banco:10} {d['periodo']} {d['tipo']:13} {d['data']} {d['titulo'][:70]}")
                elif d["tipo"] in tipos:
                    print(f"{banco:10} {d['periodo']} {d['tipo']:13} -> {_rel(baixar(d))}")


if __name__ == "__main__":
    main()

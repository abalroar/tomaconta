"""Guidance: a tabela sai de config/guidance.yaml; este módulo relê o PDF de cada trimestre e confere.

    python -m grandes_bancos.gdes.guidance            # confere o trimestre mais recente de cada banco
    python -m grandes_bancos.gdes.guidance 2T26       # confere um trimestre específico
"""
from __future__ import annotations

import logging
import re
import sys
from pathlib import Path

import yaml

from . import extrair, pdftexto
from .periodo import ordem
from .planilha import limpar, padrao

_NUM = r"^-?\d+(?:,\d+)?%?$"


def config() -> dict:
    return yaml.safe_load((extrair.CFG / "guidance.yaml").read_text())


def _ler_texto(pdf: Path, leit: dict, metricas: dict) -> dict:
    linhas = [(p, limpar(l)) for p, l in pdftexto.texto(pdf)]
    ini = next((i for i, (_, l) in enumerate(linhas) if padrao(leit["pagina"]).search(l) and
                any(padrao(m["texto"]).search(x) for _, x in linhas[i + 1:i + 6] for m in metricas.values())), None)
    out = {}
    if ini is None:
        return out
    bloco = [l for _, l in linhas[ini:ini + 40]]
    for chave, m in metricas.items():
        rx = padrao(m["texto"])
        for i, l in enumerate(bloco):
            achou = rx.search(l)
            if not achou:
                continue
            nums, mantido = pdftexto.numeros(l[achou.end():]), "mantido" in l
            for prox in bloco[i + 1:i + 3]:      # rótulo quebrado em duas linhas: o número vem logo abaixo
                if len(nums) >= 2:
                    break
                nums += pdftexto.numeros(prox)
                mantido = mantido or "mantido" in prox
            vals = [n.valor for n in nums]
            if len(vals) >= 2:
                par = vals[-2:] if (leit.get("pega") == "ultimos" or (len(vals) >= 4 and not mantido)) else vals[:2]
                out[chave] = (min(par), max(par))
            break
    return out


def _ler_visual(pdf: Path, leit: dict, metricas: dict) -> dict:
    """Slide em formato de infográfico: reconstrói linhas pela posição das palavras na página."""
    import pdfplumber

    logging.disable(logging.CRITICAL)
    out = {}
    with pdfplumber.open(pdf) as doc:
        for pag in doc.pages:
            palavras = pag.extract_words(x_tolerance=2, y_tolerance=3)
            txt = limpar(" ".join(w["text"] for w in palavras))
            if not (padrao(leit["pagina"]).search(txt) and "realizado" in txt):
                continue
            linhas: list[dict] = []
            for w in sorted(palavras, key=lambda w: (w["top"] + w["bottom"]) / 2):
                c = (w["top"] + w["bottom"]) / 2
                if linhas and abs(linhas[-1]["c"] - c) < 9:
                    linhas[-1]["w"].append(w)
                else:
                    linhas.append({"c": c, "w": [w]})
            for l in linhas:
                l["w"].sort(key=lambda w: w["x0"])
            centro = lambda w: (w["x0"] + w["x1"]) / 2
            cols = {}
            for nome, rx in leit["colunas"].items():
                w = next((w for l in linhas for w in l["w"] if padrao(rx).search(limpar(w["text"]))), None)
                if w:
                    cols[nome] = centro(w)
            for chave, m in metricas.items():
                rx = padrao(m["texto"])
                for i, l in enumerate(linhas):
                    rot = [w for w in l["w"] if not re.match(_NUM, w["text"]) and w["text"] not in ("e", "%")]
                    if not rot or not rx.search(limpar(" ".join(w["text"] for w in rot))):
                        continue
                    limite = max(w["x1"] for w in rot if w["x0"] < min(cols.values()) - 60) if cols else 0
                    toks = []
                    for l2 in linhas[i:i + 3]:
                        if l2 is not l and any(w["x0"] < limite and re.search(r"[a-z]", limpar(w["text"])) for w in l2["w"]):
                            break
                        toks += [w for w in l2["w"] if w["x0"] > limite and (re.match(_NUM, w["text"]) or limpar(w["text"]) == "mantido")]
                    porcol: dict[str, list] = {k: [] for k in cols}
                    for w in toks:
                        k = min(cols, key=lambda k: abs(cols[k] - centro(w)))
                        porcol[k].append(w["text"])
                    for nome in ("revisado", "anterior"):
                        vals = [n.valor for n in pdftexto.numeros(" ".join(t for t in porcol.get(nome, []) if t.lower() != "mantido"))]
                        if len(vals) >= 2:
                            out[chave] = (min(vals[:2]), max(vals[:2]))
                            break
                    break
            break
    logging.disable(logging.NOTSET)
    return out


def vigente(faixas: list[dict], safra: str | None = None) -> dict | None:
    ok = [f for f in faixas if safra is None or ordem(f["desde"]) <= ordem(safra)]
    return max(ok, key=lambda f: ordem(f["desde"])) if ok else None


def conferir(safra: str | None = None) -> list[tuple]:
    """Compara o guidance.yaml com o que o PDF da safra diz. Devolve (banco, métrica, status, yaml, pdf)."""
    res = []
    for banco, b in config()["bancos"].items():
        leit, metricas = b.get("leitura"), b.get("metricas") or {}
        if not leit or not metricas:
            continue
        s = safra or (extrair.safras(banco) or [None])[-1]
        pdf = extrair.RAW / banco / str(s) / f"{leit['fonte']}.pdf"
        if not pdf.exists():
            res.append((banco, "*", "sem arquivo", None, None))
            continue
        lido = (_ler_visual if leit["modo"] == "visual" else _ler_texto)(pdf, leit, metricas)
        for chave, m in metricas.items():
            v = vigente(m["faixas"], s)
            esperado = (v["min"], v["max"]) if v else None
            achado = lido.get(chave)
            status = "não lido" if achado is None else ("confere" if esperado and all(abs(a - e) < 1e-6 for a, e in zip(achado, esperado)) else "MUDOU")
            res.append((banco, chave, status, esperado, achado))
    return res


if __name__ == "__main__":
    for banco, chave, status, esp, ach in conferir(sys.argv[1] if len(sys.argv) > 1 else None):
        print(f"{banco:10} {chave:16} {status:9} yaml={esp} pdf={ach}")

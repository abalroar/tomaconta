"""'Ctrl+F' em gráfico de PDF: acha o gráfico pelo título e lê os rótulos de dados pela posição na página.

Coluna = rótulo do eixo logo abaixo (Set25, Dez, Mar/26...), da esquerda para a direita.
Série  = cor do rótulo (destaque ou neutra) + ordem do valor dentro da coluna (1 = maior, -1 = menor).
Nada é inferido do desenho: só entram os números que o banco escreveu sobre o gráfico.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from statistics import median

from .pdftexto import _chars, _linhas
from .periodo import sem_acento
from .planilha import limpar, padrao

_EIXO = re.compile(r"^(?:(?:mar|jun|set|dez)\.?/?(?:\d{2})?|[1-4]t\d{2})$")
_VALOR = re.compile(r"^-?\d{1,3}(?:,\d+)?%?$")


@dataclass
class Grafico:
    colunas: list[list[tuple[float, bool]]]   # por ponto do eixo (esq. -> dir.): (valor, cor neutra?) do maior para o menor
    pagina: int
    titulo: str


@lru_cache(maxsize=64)
def _palavras(pdf: str, pagina: int) -> list[dict]:
    import pdfplumber
    from pdfplumber.utils import extract_words

    logging.disable(logging.CRITICAL)
    try:
        with pdfplumber.open(pdf) as doc:
            return extract_words(_chars(doc.pages[pagina - 1]), x_tolerance=1.5, y_tolerance=2,
                                 extra_attrs=["non_stroking_color"])
    finally:
        logging.disable(logging.NOTSET)


def _linhas_da_pagina(ws: list[dict]) -> list[list[dict]]:
    linhas: list[list[dict]] = []
    for w in sorted(ws, key=lambda w: (w["top"], w["x0"])):
        if linhas and abs(w["top"] - linhas[-1][0]["top"]) <= 2.5:
            linhas[-1].append(w)
        else:
            linhas.append([w])
    return [sorted(l, key=lambda w: w["x0"]) for l in linhas]


def _neutra(cor) -> bool:
    """Cinza/preto/branco = neutra; qualquer cor com matiz = destaque."""
    if not isinstance(cor, (tuple, list)) or len(cor) < 3:
        return True
    if len(cor) == 4:  # CMYK
        c, m, y, k = cor
        cor = ((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k))
    return max(cor[:3]) - min(cor[:3]) < 0.15


def _centro(w) -> float:
    return (w["x0"] + w["x1"]) / 2


def ler(pdf: str, titulo_rx: str, quadro: int = 1, ocorrencia: int = 1) -> Grafico | None:
    alvo = padrao(titulo_rx)
    paginas = []
    for pag, _, limpa in _linhas(pdf):
        if alvo.search(limpa) and pag not in paginas:
            paginas.append(pag)
    vistos = 0
    for pag in paginas:
        linhas = _linhas_da_pagina(_palavras(pdf, pag))
        for i, l in enumerate(linhas):
            if not alvo.search(limpar(" ".join(w["text"] for w in l))):
                continue
            g = _ler_abaixo(linhas, i, quadro)
            if g is None:
                continue
            vistos += 1
            if vistos == ocorrencia:
                return Grafico(g, pag, " ".join(w["text"] for w in l))
    return None


def _ler_abaixo(linhas, i_titulo: int, quadro: int) -> list[list[tuple[float, bool]]] | None:
    y_titulo = linhas[i_titulo][0]["top"]
    eixo = None
    for l in linhas[i_titulo + 1:]:
        marcas = [w for w in l if _EIXO.match(sem_acento(w["text"]).lower())]
        if len(marcas) >= 3:
            eixo = marcas
            break
    if eixo is None:
        return None
    y_eixo = eixo[0]["top"]
    xs = sorted(_centro(w) for w in eixo)
    passo = median(b - a for a, b in zip(xs, xs[1:]))
    quadros = [[xs[0]]]
    for a, b in zip(xs, xs[1:]):       # dois gráficos lado a lado: o eixo recomeça depois de um vão maior
        if b - a > 1.5 * passo:
            quadros.append([])
        quadros[-1].append(b)
    if quadro > len(quadros):
        return None
    todas = [(x, q) for q, g in enumerate(quadros, 1) for x in g]
    colunas: dict[float, list[tuple[float, bool]]] = {x: [] for x in quadros[quadro - 1]}
    for l in linhas:
        for w in l:
            if not (y_titulo + 3 < w["top"] < y_eixo - 1) or not _VALOR.match(w["text"]):
                continue
            x, q = min(todas, key=lambda t: abs(t[0] - _centro(w)))
            if q == quadro and abs(x - _centro(w)) <= 0.5 * passo:
                colunas[x].append((float(w["text"].rstrip("%").replace(",", ".")), _neutra(w.get("non_stroking_color"))))
    return [sorted(v, reverse=True) for _, v in sorted(colunas.items())]

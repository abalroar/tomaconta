"""'Ctrl+F' em gráfico de PDF: acha o gráfico pelo título e lê os rótulos de dados pela posição na página.

Coluna = rótulo do eixo logo abaixo (Set25, Dez, Mar/26...), da esquerda para a direita.
Série  = cor do rótulo (destaque ou neutra) + ordem do valor dentro da coluna (1 = maior, -1 = menor).
Nada é inferido do desenho: só entram os números que o banco escreveu sobre o gráfico.

Gráficos lado a lado: o título define a faixa horizontal do gráfico (até o título vizinho na mesma altura), e o eixo e
os rótulos só valem dentro dela. Dois quadros sob um mesmo título se separam por um vão maior no eixo ou pelo ano que
recomeça (Dez22 … Dez24 | Dez22 … Dez24). O trimestre de cada coluna sai do próprio eixo (Set20, Set21, Dez, Mar22…)
quando dá para ler; senão, a última coluna é o trimestre do arquivo e as anteriores recuam uma a uma.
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
    eixo: list[str] | None = None             # rótulos do eixo do quadro lido, da esquerda para a direita


_MES_TRI = {"mar": 1, "jun": 2, "set": 3, "sep": 3, "dez": 4, "dec": 4}


def periodos(eixo: list[str] | None) -> list[str] | None:
    """Trimestre de cada rótulo do eixo: 'Set20', 'Set21', 'Dez', 'Mar22', 'Jun' -> 3T20, 3T21, 4T21, 1T22, 2T22.
    Rótulo sem ano herda o do anterior (e vira o ano quando o trimestre recomeça). None se algum não der para ler."""
    if not eixo:
        return None
    out, ano, tri_ant = [], None, None
    for r in eixo:
        t = sem_acento(r).lower().replace(".", "").replace("/", "")
        if m := re.match(r"^([1-4])t(\d{2})$", t):
            tri, ano = int(m[1]), int(m[2])
        elif m := re.match(r"^(mar|jun|set|sep|dez|dec)(\d{2})?$", t):
            tri = _MES_TRI[m[1]]
            if m[2]:
                ano = int(m[2])
            elif ano is None:
                return None
            elif tri_ant is not None and tri <= tri_ant:
                ano += 1
        else:
            return None
        out.append(f"{tri}T{ano:02d}")
        tri_ant = tri
    return out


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
            faixa, titulo, vao = _faixa(linhas, i, alvo)
            g = _ler_abaixo(linhas, i, quadro, faixa, vao)
            if g is None:
                continue
            vistos += 1
            if vistos == ocorrencia:
                return Grafico(g[0], pag, titulo, g[1])
    return None


def _trechos(l: list[dict], vao: float = 20) -> list[list[dict]]:
    """Linha partida onde há um vão horizontal grande (dois títulos de gráficos lado a lado na mesma linha)."""
    out = [[l[0]]]
    for a, b in zip(l, l[1:]):
        if b["x0"] - a["x1"] > vao:
            out.append([])
        out[-1].append(b)
    return out


def _faixa(linhas, i: int, alvo) -> tuple[tuple[float, float], str]:
    """Faixa horizontal do gráfico: do fim do texto à esquerda do título até o começo do título vizinho à direita,
    na mesma altura (±12 pt; só conta texto com palavra, não rótulo de dado). Título sozinho na altura: a página toda."""
    l = linhas[i]
    trechos = _trechos(l)
    meu = next((t for t in trechos if alvo.search(limpar(" ".join(w["text"] for w in t)))), l)
    x0, x1, y = meu[0]["x0"], meu[-1]["x1"], meu[0]["top"]
    esq, dir_ = 0.0, float("inf")
    for outra in linhas:
        if abs(outra[0]["top"] - y) > 12:
            continue
        for t in _trechos(outra):
            if t is meu or t[0] is meu[0]:
                continue
            if not re.search(r"[^\W\d_]{3}", " ".join(w["text"] for w in t)):   # rótulo de dado (5,8) não é título vizinho
                continue
            if t[-1]["x1"] <= x0 - 10:
                esq = max(esq, t[-1]["x1"])
            elif t[0]["x0"] >= x1 + 10:
                dir_ = min(dir_, t[0]["x0"])
    return (esq, dir_), " ".join(w["text"] for w in meu), (x0, x1)


def _recomeca(a: str, b: str) -> bool:
    """O eixo volta no tempo (Dez24 seguido de Dez22): começa outro quadro."""
    pa, pb = periodos([a]), periodos([b])
    return bool(pa and pb) and (int(pb[0][2:]), int(pb[0][0])) < (int(pa[0][2:]), int(pa[0][0]))


def _ler_abaixo(linhas, i_titulo: int, quadro: int, faixa: tuple[float, float] = (0.0, float("inf")),
                vao: tuple[float, float] | None = None):
    """`vao`: extensão horizontal do título. O eixo do gráfico tem de passar por baixo dele (o eixo de um gráfico vizinho,
    mais à direita e mais alto na página, não serve)."""
    y_titulo = linhas[i_titulo][0]["top"]
    dentro = lambda w: faixa[0] - 2 <= _centro(w) < faixa[1] - 2
    sob = lambda ms: vao is None or any(vao[0] - 25 <= _centro(w) <= vao[1] + 25 for w in ms)
    eixo = None
    for l in linhas[i_titulo + 1:]:
        marcas = [w for w in l if _EIXO.match(sem_acento(w["text"]).lower()) and dentro(w)]
        if len(marcas) >= 3 and sob(marcas):
            eixo = sorted(marcas, key=_centro)
            break
    if eixo is None:
        return None
    y_eixo = eixo[0]["top"]
    xs = [_centro(w) for w in eixo]
    passo = median(b - a for a, b in zip(xs, xs[1:]))
    quadros, textos = [[xs[0]]], [[eixo[0]["text"]]]
    ultimo_com_ano = eixo[0]["text"]
    for (a, b), w in zip(zip(xs, xs[1:]), eixo[1:]):   # dois gráficos lado a lado: vão maior no eixo ou ano que recomeça
        if b - a > 1.5 * passo or (re.search(r"\d", w["text"]) and _recomeca(ultimo_com_ano, w["text"])):
            quadros.append([])
            textos.append([])
        quadros[-1].append(b)
        textos[-1].append(w["text"])
        if re.search(r"\d", w["text"]):
            ultimo_com_ano = w["text"]
    if quadro > len(quadros):
        return None
    todas = [(x, q) for q, g in enumerate(quadros, 1) for x in g]
    colunas: dict[float, list[tuple[float, bool]]] = {x: [] for x in quadros[quadro - 1]}
    for l in linhas:
        for w in l:
            if not (y_titulo + 3 < w["top"] < y_eixo - 1) or not _VALOR.match(w["text"]) or not dentro(w):
                continue
            x, q = min(todas, key=lambda t: abs(t[0] - _centro(w)))
            if q == quadro and abs(x - _centro(w)) <= 0.5 * passo:
                colunas[x].append((float(w["text"].rstrip("%").replace(",", ".")), _neutra(w.get("non_stroking_color"))))
    return [sorted(v, reverse=True) for _, v in sorted(colunas.items())], textos[quadro - 1]

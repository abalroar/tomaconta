"""Âncora pelo histórico: acha um número no arquivo novo mesmo quando a regra (Ctrl+F pelo rótulo) não acha.

As planilhas e as tabelas dos releases repetem os trimestres anteriores. Se o banco renomeia a linha ou a aba,
a linha certa ainda é a única cujos valores dos trimestres passados batem com os que a base já tem.
O número achado assim entra na base com a origem marcada "âncora ›" e fica "a conferir" até a regra ser ajustada.

Critério: pelo menos 3 trimestres passados iguais (planilha) ou 2 colunas de comparação iguais (PDF),
e um único valor candidato para o trimestre novo. Empate com valores diferentes = ambíguo = não usa.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from . import pdftexto, planilha
from .periodo import deslocar, eh_trimestre

MARCA = "âncora › "


def bate(a: float, b: float) -> bool:
    return abs(a - b) <= max(5e-4 * abs(b), 1e-6)


def _unico(cands: list, novo: Callable) -> object | None:
    if not cands:
        return None
    melhor = max(c[0] for c in cands)
    top = [c for c in cands if c[0] == melhor]
    return top[0] if all(bate(novo(c), novo(top[0])) for c in top) else None


def em_planilha(arq: Path, safra: str, conhecidos: dict[str, float], conv: Callable[[float], float], regra: dict | None = None):
    """Devolve ({período: valor bruto}, origem) da linha que reproduz o histórico, ou None.
    Em empate (a mesma linha repetida em várias abas), fica a da aba e do rótulo mais parecidos com a regra antiga."""
    regra = regra or {}
    parece = lambda rx, txt: bool(rx) and bool(planilha.padrao(rx.lstrip("^").rstrip("$")[:12]).search(planilha.limpar(txt)))
    cands = []
    for aba in planilha.abrir(str(arq)).abas():
        for n, rot, vals in aba.linhas_com_valores():
            if safra not in vals:
                continue
            comuns = [p for p in vals if p != safra and eh_trimestre(p) and p in conhecidos]
            if len(comuns) < 3:
                continue
            ok = sum(bate(conv(vals[p]), conhecidos[p]) for p in comuns)
            if ok >= 3 and ok >= 0.75 * len(comuns):
                cands.append((ok, aba.titulo, n, rot, vals, parece(regra.get("aba"), aba.titulo) + parece(regra.get("linha"), rot)))
    cands.sort(key=lambda c: -c[5])
    c = _unico(cands, lambda c: conv(c[4][safra]))
    if c is None:
        return None
    _, titulo, n, rot, vals, _ = c
    return vals, f"{MARCA}{arq.name} › {titulo.strip()} › linha {n} › “{rot[:70]}”"


def em_pdf(arq: Path, safra: str, conhecidos: dict[str, float], colunas: list, conv: Callable[[float], float],
           kerning: bool, so_pct: bool):
    """Linha de tabela do release cujas colunas de comparação (trimestre anterior, ano anterior...) batem com a base.
    Devolve (números a partir da coluna do trimestre, página, linha) ou None."""
    if 0 not in colunas:
        return None
    i0 = colunas.index(0)
    conhecidas = [(i - i0, conhecidos[deslocar(safra, d)]) for i, d in enumerate(colunas)
                  if d not in (None, 0) and deslocar(safra, d) in conhecidos]
    if len(conhecidas) < 2:
        return None
    cands = []
    for pag, bruta, limpa in pdftexto._linhas(str(arq)):
        nums = [n for n in pdftexto.numeros(limpa, kerning) if n.pct or not so_pct]
        for s in range(len(nums)):
            if all(0 <= s + k < len(nums) and bate(conv(nums[s + k].valor), v) for k, v in conhecidas):
                cands.append((len(conhecidas), pag, bruta, nums[s - i0:] if s >= i0 else None))
    cands = [c for c in cands if c[3]]
    c = _unico(cands, lambda c: conv(c[3][i0].valor))
    if c is None:
        return None
    return c[3], c[1], c[2]

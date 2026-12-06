"""'Ctrl+F' em planilhas de séries históricas: acha a aba, a linha pelo rótulo e devolve valor por período."""
from __future__ import annotations

import re
import warnings
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import openpyxl

from .periodo import normalizar, sem_acento

warnings.filterwarnings("ignore", module="openpyxl")
MAX_LINHAS, MAX_COLUNAS = 700, 600


def limpar(s) -> str:
    """Rótulo comparável: sem acento, minúsculo, sem notas de rodapé '(1)' / '¹' e sem pontilhado."""
    s = re.sub(r"[¹²³⁴⁵⁶⁷⁸⁹⁰]", " ", str(s))  # antes de tirar acento: NFKD transformaria '¹' em '1'
    s = sem_acento(s).lower()
    s = re.sub(r"\(\d{1,2}\)|\(\*+\)|\*|\.{3,}", " ", s)
    return re.sub(r"\s+", " ", s).strip(" :|")


def padrao(rx: str) -> re.Pattern:
    return re.compile(sem_acento(rx), re.IGNORECASE)


@dataclass
class Achado:
    valores: dict[str, float]
    aba: str
    linha: int
    rotulo: str


class Aba:
    def __init__(self, ws):
        self.titulo = ws.title
        self.linhas = [tuple(r) for r in ws.iter_rows(values_only=True, max_row=MAX_LINHAS, max_col=MAX_COLUNAS)]
        self.cabecalhos: dict[int, dict[str, int]] = {}
        for i, linha in enumerate(self.linhas):
            cols: dict[str, int] = {}
            cheias = 0
            for j, v in enumerate(linha):
                if v is None or (isinstance(v, str) and not v.strip()):
                    continue
                cheias += 1
                p = normalizar(v)
                if p and p not in cols:
                    cols[p] = j
            if len(cols) >= 3 and len(cols) >= 0.5 * cheias:
                self.cabecalhos[i] = cols

    def _rotulo(self, linha: tuple, primeira_col: int) -> str:
        partes = [v for v in linha[: max(primeira_col, 1)] if isinstance(v, str) and v.strip()]
        return limpar(" | ".join(partes))

    def _subcolunas(self, i: int, rx: str) -> dict[str, int]:
        """Cabeçalho duplo (período em cima, 'Estágio 3'/'Total' embaixo): acha a subcoluna de cada período."""
        alvo, cab = padrao(rx), self.cabecalhos[i]
        inicios = sorted(cab.values())
        out = {}
        for p, j in cab.items():
            fim = next((k for k in inicios if k > j), j + 12)
            for sub in self.linhas[i + 1 : i + 3]:
                achou = next((k for k in range(j, min(fim, len(sub))) if isinstance(sub[k], str) and alvo.search(limpar(sub[k]))), None)
                if achou is not None:
                    out[p] = achou
                    break
        return out

    def linhas_com_valores(self):
        """Toda linha de dado sob um cabeçalho de períodos: (nº da linha, rótulo, {período: valor}). Usado pela âncora."""
        cab, primeira = None, 0
        for i, linha in enumerate(self.linhas):
            if i in self.cabecalhos:
                cab, primeira = self.cabecalhos[i], min(self.cabecalhos[i].values())
                continue
            if cab is None:
                continue
            vals = {p: float(linha[j]) for p, j in cab.items()
                    if j < len(linha) and isinstance(linha[j], (int, float)) and not isinstance(linha[j], bool)}
            if vals:
                yield i + 1, self._rotulo(linha, primeira), vals

    def buscar(self, rx: str, apos: str | None = None, ocorrencia: int = 1, subcoluna: str | None = None) -> Achado | None:
        alvo, ancora = padrao(rx), padrao(apos) if apos else None
        cab, liberado, vistos = None, ancora is None, 0
        primeira = 0
        for i, linha in enumerate(self.linhas):
            if i in self.cabecalhos:
                primeira = min(self.cabecalhos[i].values())
                cab = self._subcolunas(i, subcoluna) if subcoluna else self.cabecalhos[i]
                continue
            if cab is None:
                continue
            rot = self._rotulo(linha, primeira)
            if not rot:
                continue
            if not liberado:
                if not ancora.search(rot):
                    continue
                liberado = True
            if not alvo.search(rot):
                continue
            vals = {p: float(linha[j]) for p, j in cab.items()
                    if j < len(linha) and isinstance(linha[j], (int, float)) and not isinstance(linha[j], bool)}
            if not vals:
                continue
            vistos += 1
            if vistos == ocorrencia:
                return Achado(vals, self.titulo, i + 1, rot)
        return None


class Pasta:
    def __init__(self, caminho: Path):
        self.caminho = caminho
        self._wb = openpyxl.load_workbook(caminho, read_only=True, data_only=True)
        self._abas: dict[str, Aba] = {}

    def abas(self) -> list[Aba]:
        for ws in self._wb.worksheets:
            if ws.title not in self._abas:
                self._abas[ws.title] = Aba(ws)
        return [self._abas[ws.title] for ws in self._wb.worksheets]

    def aba(self, rx: str) -> Aba | None:
        alvo = padrao(rx)
        for ws in self._wb.worksheets:
            if alvo.search(limpar(ws.title)):
                if ws.title not in self._abas:
                    self._abas[ws.title] = Aba(ws)
                return self._abas[ws.title]
        return None


@lru_cache(maxsize=32)
def abrir(caminho: str) -> Pasta:
    return Pasta(Path(caminho))

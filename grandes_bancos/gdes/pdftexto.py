"""'Ctrl+F' em PDFs de release: converte em texto (com cache) e lê os números da linha cujo rótulo casa."""
from __future__ import annotations

import logging
import re
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .planilha import limpar, padrao

_NUM = re.compile(r"\(?-?\d{1,3}(?:\.\d{3})+(?:,\d+)?\)?%?|\(?-?\d+(?:,\d+)?\)?%?")


def _chars(pag) -> list[dict]:
    """Caracteres da página. Texto só reduzido (matriz a,0,0,d com '-0.0') vem marcado como não-vertical
    pelo pdfplumber e sairia letra por letra: aqui volta a ser tratado como texto normal."""
    out = []
    for c in pag.chars:
        if not c.get("upright", True):
            a, b, cc, d = c["matrix"][:4]
            if abs(b) < 1e-6 and abs(cc) < 1e-6 and a > 0 and d > 0:
                c = dict(c, upright=True)
        out.append(c)
    return out


def texto(pdf: Path) -> list[tuple[int, str]]:
    """Linhas do PDF como (página, texto). O .txt fica em cache ao lado do PDF."""
    cache = pdf.with_suffix(".txt")
    source = pdf.stat()
    if not cache.exists() or cache.stat().st_mtime_ns < source.st_mtime_ns:
        import pdfplumber
        from pdfplumber.utils import chars_to_textmap

        # Uma segunda execução pode começar enquanto o PDF é lido. Apenas o
        # texto concluído ganha o nome definitivo, no mesmo sistema de arquivos.
        with tempfile.TemporaryDirectory(dir=cache.parent, prefix=".leitura-") as folder:
            candidate = Path(folder) / cache.name
            previous = logging.root.manager.disable
            logging.disable(logging.CRITICAL)
            try:
                with pdfplumber.open(pdf) as doc, candidate.open("w", encoding="utf-8") as out:
                    for i, pag in enumerate(doc.pages, 1):
                        try:
                            t = chars_to_textmap(_chars(pag), layout_bbox=pag.bbox, layout_width=pag.width, layout_height=pag.height,
                                                 x_tolerance=1.5, y_tolerance=3).as_string or ""
                        except Exception:  # página com fonte quebrada não derruba o resto
                            t = ""
                        out.write(f"\n=== p{i} ===\n{t}\n")
            finally:
                logging.disable(previous)
            current = pdf.stat()
            if (source.st_dev, source.st_ino, source.st_mtime_ns, source.st_size) != (
                    current.st_dev, current.st_ino, current.st_mtime_ns, current.st_size):
                raise RuntimeError("O PDF de RI mudou durante a extração. Repita a leitura.")
            candidate.replace(cache)
    linhas, pag = [], 0
    for l in cache.read_text(encoding="utf-8").splitlines():
        if m := re.match(r"^=== p(\d+) ===$", l):
            pag = int(m[1])
        elif l.strip():
            linhas.append((pag, l.strip()))
    return linhas


def _colar_kerning(s: str) -> str:
    """Alguns PDFs quebram o milhar: '7 9.699' -> '79.699', '1 .844' -> '1.844'."""
    s = re.sub(r"(?<![\d.,])(\d{1,3}) (?=\.\d{3}(?!\d))", r"\1", s)
    for _ in range(2):
        s = re.sub(r"(?<![\d.,])(\d) (?=\d{1,2}\.\d{3}(?!\d))", r"\1", s)
        s = re.sub(r"(?<![\d.,])(\d{2}) (?=\d\.\d{3}(?!\d))", r"\1", s)
    return s


@dataclass
class Numero:
    valor: float
    pct: bool
    inteiro: bool = True   # sem vírgula decimal (saldo em R$ milhões, não variação % de tabela)


def numeros(trecho: str, kerning: bool = True) -> list[Numero]:
    out = []
    for tok in _NUM.findall(_colar_kerning(trecho) if kerning else trecho):
        pct, neg = tok.endswith("%"), tok.startswith("(") or "-" in tok
        v = float(tok.strip("()%-").replace(".", "").replace(",", "."))
        out.append(Numero(-v if neg else v, pct, "," not in tok and not pct))
    return out


@dataclass
class AchadoPdf:
    numeros: list[Numero]
    pagina: int
    linha: str


@lru_cache(maxsize=32)
def _linhas(pdf: str) -> list[tuple[int, str, str]]:
    return [(p, l, limpar(l)) for p, l in texto(Path(pdf))]


def buscar(pdf: Path, rx: str, apos: str | None = None, ocorrencia: int = 1,
           so_pct: bool = False, min_numeros: int = 1, kerning: bool = True, seguintes: int = 0) -> AchadoPdf | None:
    """`seguintes`: quantas linhas depois da achada entram no trecho (frase que quebra antes do número)."""
    alvo, ancora = padrao(rx), padrao(apos) if apos else None
    liberado, vistos = ancora is None, 0
    linhas = _linhas(str(pdf))
    for i, (pag, bruta, limpa) in enumerate(linhas):
        if not liberado:
            liberado = bool(ancora.search(limpa))
            if not liberado:
                continue
        m = alvo.search(limpa)
        if not m:
            continue
        resto = " ".join([limpa[m.end():]] + [l[2] for l in linhas[i + 1:i + 1 + seguintes]])
        nums = numeros(resto, kerning)
        if so_pct:
            nums = [n for n in nums if n.pct]
        if len(nums) < min_numeros:
            continue
        vistos += 1
        if vistos == ocorrencia:
            return AchadoPdf(nums, pag, bruta)
    return None

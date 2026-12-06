"""Normaliza cabeçalhos de período: '3T26', '3Q26', '1Q 2011', 'Set26', 'Set/26', '30/set/26', '30/09/2026', datas e anos
-> '3T26' / '2025'."""
from __future__ import annotations

import datetime as dt
import re
import unicodedata

MESES = {"jan": 1, "fev": 2, "feb": 2, "mar": 3, "abr": 4, "apr": 4, "mai": 5, "may": 5, "jun": 6, "jul": 7,
         "ago": 8, "aug": 8, "set": 9, "sep": 9, "out": 10, "oct": 10, "nov": 11, "dez": 12, "dec": 12}
_M = "|".join(MESES)
_RX_TRI = re.compile(r"^([1-4])[tq](\d{2}|\d{4})$")
_RX_MES = re.compile(rf"^(?:\d{{1,2}}[/\-. ])?({_M})[a-z]*[/\-. ]?(\d{{2}}|\d{{4}})$")
_RX_ANO = re.compile(r"^(19|20)\d{2}$")
_RX_ACUM = re.compile(r"^(\d{1,2}m|[12]s)(\d{2})$")
_RX_DATA = re.compile(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})$")      # 30/09/2026 (ou 09/30/2026, no padrão americano)
_RX_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[t ].*)?$")


def sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def _tri(mes: int, ano: int) -> str | None:
    return f"{mes // 3}T{ano % 100:02d}" if mes in (3, 6, 9, 12) else None


def normalizar(v) -> str | None:
    """Devolve a chave do período ou None se a célula não for um cabeçalho de período."""
    if isinstance(v, (dt.datetime, dt.date)):
        return _tri(v.month, v.year)
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return str(int(v)) if float(v).is_integer() and 1990 <= v <= 2100 else None
    s = sem_acento(str(v)).strip().lower().replace(" ", "")
    if m := _RX_TRI.match(s):
        return f"{m[1]}T{m[2][-2:]}"
    if m := _RX_MES.match(s):
        return _tri(MESES[m[1]], int(m[2][-2:]))
    if _RX_ANO.match(s):
        return s
    if m := _RX_DATA.match(s):
        a, b = int(m[1]), int(m[2])
        mes = b if b <= 12 else a
        return _tri(mes, int(m[3]))
    if m := _RX_ISO.match(s):
        return _tri(int(m[2]), int(m[1]))
    if m := _RX_ACUM.match(s):
        return f"{m[1].upper()}{m[2]}"
    return None


def eh_trimestre(p: str) -> bool:
    return bool(re.match(r"^[1-4]T\d{2}$", p))


def ordem(p: str) -> tuple[int, int]:
    """Chave de ordenação cronológica (ano, trimestre); anos cheios ficam após o 4T."""
    if eh_trimestre(p):
        return 2000 + int(p[2:]), int(p[0])
    if _RX_ANO.match(p):
        return int(p), 5
    return 9999, 9


def deslocar(p: str, n: int) -> str:
    """deslocar('3T26', -1) -> '2T26'; deslocar('1T26', -4) -> '1T25'."""
    ano, tri = ordem(p)
    k = ano * 4 + (tri - 1) + n
    return f"{k % 4 + 1}T{(k // 4) % 100:02d}"

"""Competências de IF.data e COSIF. T/AAAA identifica trimestre, MM/AAAA identifica mês."""
from datetime import date
from functools import lru_cache
import re


def ano_mes(valor, *, mensal: bool = False) -> tuple[int | None, int | None]:
    if isinstance(valor, date) and valor == valor:
        return valor.year, valor.month
    return _interpretar(str(valor).strip(), mensal)


@lru_cache(maxsize=2048)
def _interpretar(texto: str, mensal: bool) -> tuple[int | None, int | None]:
    if re.fullmatch(r"\d{5,6}(?:\d{2})?\.0+", texto):
        texto = texto.split(".", 1)[0]
    dia = 1
    br = re.fullmatch(r"(\d{1,2})\s*([Tt]?)/(\d{4}|\d{2})", texto)
    if br:
        parte, trimestre, ano_txt = br.groups()
        ano = int(ano_txt) + (2000 if len(ano_txt) == 2 else 0)
        mes = int(parte)
        if trimestre or (not mensal and parte in ("1", "2", "3", "4")):
            mes *= 3
    elif data_br := re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", texto):
        dia, mes, ano = map(int, data_br.groups())
    elif iso := re.fullmatch(r"(\d{4})[-/]?(\d{1,2})(?:-?(\d{2}))?", texto):
        ano, mes = int(iso[1]), int(iso[2])
        dia = int(iso[3] or 1)
    else:
        return None, None
    if ano < 1900:
        return None, None
    try:
        date(ano, mes, dia)
    except ValueError:
        return None, None
    return ano, mes


def mapear_unicos(serie, funcao):
    """``serie.map(funcao)`` com uma chamada por valor distinto. A função depende só do valor."""
    if serie.hasnans:
        return serie.map(funcao)
    return serie.map({valor: funcao(valor) for valor in serie.unique()}.__getitem__)


def referencia(valor) -> str:
    ano, mes = ano_mes(valor)
    return f"{ano}{mes:02d}" if ano else ""


def trimestre_final(parte) -> int | None:
    """Somente fechamentos trimestrais, com distinção entre 3 e 03."""
    _, mes = ano_mes(f"{parte}/2000")
    return mes // 3 if mes and mes % 3 == 0 else None

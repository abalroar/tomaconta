"""Decide em quais meses o Explorador COSIF precisa abrir o ZIP mensal do BCB.

O BCB republica meses já importados quando chega um balanço atrasado. Conta sem linha
na base pode, portanto, existir no ZIP atual. `cosif_zips_conferidos.json` guarda, por mês,
a versão (ETag e SHA-256) do ZIP já comparado com a base e as contas que só ele tem. Um HEAD
diz se o BCB ainda publica aquela versão; o ZIP só é lido quando pode acrescentar algo.
Regere o arquivo com `python tools/conferir_zips_cosif.py` depois de atualizar a base.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, wait
from functools import lru_cache
import hashlib
import json
import logging
from pathlib import Path
import threading
import time
from typing import Iterable, Optional
import zipfile

import pandas as pd
import requests

from utils.periodos import referencia

from .bloprudencial import FILE_SUFFIX, build_bloprudencial_url

logger = logging.getLogger("ifdata_cache.cosif_zips")

CONFERIDOS_PATH = Path(__file__).with_name("cosif_zips_conferidos.json")
PRAZO_CONSULTA = 4.0  # segundos para todos os HEADs juntos
CONSULTAS_SIMULTANEAS = 16
VALIDADE, VALIDADE_FALHA = 3600, 60

Pares = frozenset  # {(documento, conta)}
_trava = threading.Lock()
_versoes: dict[str, tuple[float, Optional[str]]] = {}
_aprendidos: dict[tuple[str, str], Pares] = {}


def _digitos(valor) -> str:
    return "".join(ch for ch in str(valor or "") if ch.isdigit())


def _coluna(nomes: Iterable[str], candidatas: tuple[str, ...]) -> Optional[str]:
    nomes = set(nomes)
    return next((nome for nome in candidatas if nome in nomes), None)


_DOCUMENTO = ("DOCUMENTO", "Documento", "doc", "cadoc")
_CONTA = ("CONTA", "Conta", "codigo_conta", "COD_CONTA")


@lru_cache(maxsize=4)
def _pares_do_parquet(caminho: str, _versao: tuple) -> dict[str, Pares]:
    import pyarrow.parquet as pq

    nomes = pq.read_schema(caminho).names
    colunas = [_coluna(nomes, ("DATA_BASE", "Data_Base", "data_base", "Período")),
               _coluna(nomes, _DOCUMENTO), _coluna(nomes, _CONTA)]
    if None in colunas:
        return {}
    tabela = pq.read_table(caminho, columns=colunas).group_by(colunas).aggregate([])
    meses: dict[str, set] = {}
    for mes, documento, conta in zip(*(tabela[nome].to_pylist() for nome in colunas)):
        meses.setdefault(referencia(mes), set()).add((_digitos(documento), _digitos(conta)))
    return {mes: frozenset(pares) for mes, pares in meses.items() if mes}


def _versao(caminho: Path) -> tuple:
    info = caminho.stat()
    return info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def pares_da_base(caminho: Path) -> dict[str, Pares]:
    """(documento, conta) de cada mês do parquet, lidos uma vez por versão do arquivo."""
    return _pares_do_parquet(str(caminho), _versao(caminho))


def pares_do_zip(df: pd.DataFrame) -> Pares:
    documento, conta = _coluna(df.columns, _DOCUMENTO), _coluna(df.columns, _CONTA)
    if documento is None or conta is None:
        return frozenset()
    unicos = df[[documento, conta]].drop_duplicates()
    return frozenset((_digitos(d), _digitos(c)) for d, c in unicos.itertuples(index=False))


@lru_cache(maxsize=512)
def assinatura(pares: Pares) -> str:
    return hashlib.sha256("|".join(sorted(f"{d}:{c}" for d, c in pares)).encode()).hexdigest()


@lru_cache(maxsize=1)
def _conferidos() -> dict[str, dict]:
    try:
        return json.loads(CONFERIDOS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logger.warning("Conferência dos ZIPs do COSIF indisponível")
        return {}


@lru_cache(maxsize=128)
def _sha_do_zip(caminho: str, _versao: tuple) -> str:
    return hashlib.sha256(Path(caminho).read_bytes()).hexdigest()


def _zip_em_disco(cache_dir: Path, mes: str) -> Optional[str]:
    caminho = cache_dir / "zips" / f"{mes}{FILE_SUFFIX}"
    if not caminho.is_file() or not zipfile.is_zipfile(caminho):
        return None
    return _sha_do_zip(str(caminho), _versao(caminho))


def _consultar(mes: str) -> str:
    """ETag do ZIP publicado; vazio quando o BCB responde outra coisa (às vezes, HTML com status 200)."""
    for _ in range(2):
        resposta = requests.head(build_bloprudencial_url(mes), timeout=PRAZO_CONSULTA, allow_redirects=True)
        if resposta.status_code == 200 and "zip" in resposta.headers.get("Content-Type", "").lower():
            return resposta.headers.get("ETag", "")
    return ""


def versoes_publicadas(meses: Iterable[str]) -> dict[str, Optional[str]]:
    """ETag atual de cada mês, em paralelo; None quando o BCB não respondeu no prazo."""
    meses, agora = list(meses), time.monotonic()
    with _trava:
        conhecidas = {mes: _versoes[mes][1] for mes in meses if mes in _versoes and _versoes[mes][0] > agora}
    faltam = [mes for mes in meses if mes not in conhecidas]
    if not faltam:
        return conhecidas
    executor = ThreadPoolExecutor(min(CONSULTAS_SIMULTANEAS, len(faltam)), thread_name_prefix="cosif-head")
    tarefas = {executor.submit(_consultar, mes): mes for mes in faltam}
    prontas, _ = wait(tarefas, timeout=PRAZO_CONSULTA)
    executor.shutdown(wait=False, cancel_futures=True)
    for tarefa, mes in tarefas.items():
        etag = tarefa.result() if tarefa in prontas and tarefa.exception() is None else None
        conhecidas[mes] = etag
        with _trava:
            _versoes[mes] = (time.monotonic() + (VALIDADE if etag else VALIDADE_FALHA), etag)
    sem_resposta = [mes for mes in faltam if conhecidas[mes] is None]
    if sem_resposta:
        logger.warning("BCB não confirmou a versão do COSIF de %s; a tela usa a base", ", ".join(sem_resposta))
    return conhecidas


def meses_que_exigem_zip(caminho: Path, meses: Iterable[str], documento: Optional[str], conta: Optional[str],
                         cache_dir: Path) -> list[str]:
    """Dos meses sem linha na base para a conta, os que o ZIP do BCB pode completar."""
    meses, base = list(meses), pares_da_base(caminho)
    documento, conta = _digitos(documento), _digitos(conta)

    def acrescenta(extras: Pares) -> bool:
        return any((not documento or d == documento) and (not conta or c == conta) for d, c in extras)

    ler, consultar = set(), {}
    for mes in meses:
        if mes not in base:
            ler.add(mes)
            continue
        marca, conferido = assinatura(base[mes]), _conferidos().get(mes, {})
        if conferido.get("base") != marca:
            conferido = {}
        extras = frozenset(tuple(par.split(":")) for par in conferido.get("so_no_zip", ()))
        sha = _zip_em_disco(cache_dir, mes)
        if sha is None:
            consultar[mes] = (conferido.get("etag"), extras)
            continue
        extras = _aprendidos.get((sha, marca), extras if conferido.get("sha256") == sha else None)
        if extras is None or acrescenta(extras):
            ler.add(mes)
    if consultar:
        atuais = versoes_publicadas(sorted(consultar))
        for mes, (etag, extras) in consultar.items():
            atual = atuais[mes]
            if atual is None:
                continue  # BCB fora do ar: a base responde na hora
            mesma_versao = etag is not None and atual in (etag, "")
            if not mesma_versao or acrescenta(extras):
                ler.add(mes)
    return [mes for mes in meses if mes in ler]


def registrar_zip_lido(caminho: Path, mes: str, df: pd.DataFrame, cache_dir: Path) -> None:
    """Lembra o que o ZIP lido tem a mais, para a próxima conta não precisar relê-lo."""
    base, sha = pares_da_base(caminho).get(mes), _zip_em_disco(cache_dir, mes)
    if base is not None and sha is not None:
        with _trava:
            _aprendidos[(sha, assinatura(base))] = pares_do_zip(df) - base

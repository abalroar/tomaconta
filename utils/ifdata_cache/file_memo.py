"""Hash e JSON memorizados pela identidade do arquivo (inode, tamanho, mtime, ctime).

Serve só ao caminho de leitura das telas. Quem grava, publica, baixa ou restaura relê o
arquivo inteiro: `BaseCache._sha256` e `sha256_file` não passam por aqui, e
`locked_cache_update` roda dentro de `leitura_integral`.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import threading
import time
from collections import OrderedDict
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable

_LOCK = threading.Lock()
_MEMO: "OrderedDict[tuple, tuple]" = OrderedDict()
_MAX = 256
_RACY_NS = 50_000_000  # escrita recente demais para o relógio do filesystem distinguir
_VALIDADE = 3600.0  # reconfere o conteúdo mesmo sem sinal de mudança (defeito de disco não altera o ctime)
_SEM_MEMO = threading.local()


@contextmanager
def leitura_integral():
    """Desliga a memória nesta thread: gravação e publicação conferem os bytes atuais."""
    anterior = getattr(_SEM_MEMO, "ativo", False)
    _SEM_MEMO.ativo = True
    try:
        yield
    finally:
        _SEM_MEMO.ativo = anterior


def _somente_leitura(self, *_args, **_kwargs):
    raise TypeError("Metadata compartilhada é somente leitura; copie com copy.deepcopy antes de alterar")


class JsonDict(dict):
    """dict que recusa alteração; cópia e pickle voltam a ser dict comum."""

    __setitem__ = __delitem__ = __ior__ = _somente_leitura
    clear = pop = popitem = setdefault = update = _somente_leitura

    def __deepcopy__(self, memo):
        return {chave: copy.deepcopy(valor, memo) for chave, valor in self.items()}

    def __copy__(self):
        return dict(self)

    def __reduce_ex__(self, _protocolo):
        return dict, (dict(self),)


class JsonList(list):
    """list que recusa alteração; cópia e pickle voltam a ser list comum."""

    __setitem__ = __delitem__ = __iadd__ = __imul__ = _somente_leitura
    append = clear = extend = insert = pop = remove = reverse = sort = _somente_leitura

    def __deepcopy__(self, memo):
        return [copy.deepcopy(valor, memo) for valor in self]

    def __copy__(self):
        return list(self)

    def __reduce_ex__(self, _protocolo):
        return list, (list(self),)


def _congelar(valor: Any) -> Any:
    if isinstance(valor, dict):
        return JsonDict((chave, _congelar(item)) for chave, item in valor.items())
    if isinstance(valor, list):
        return JsonList(map(_congelar, valor))
    return valor


def _stamp(st: os.stat_result) -> tuple:
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def _memo(kind: str, path: Path, compute: Callable[[Any], Any]) -> Any:
    key = (kind, os.fspath(path))
    stamp = _stamp(os.stat(path))
    with _LOCK:
        hit = None if getattr(_SEM_MEMO, "ativo", False) else _MEMO.get(key)
        if hit and hit[0] == stamp and time.monotonic() - hit[2] < _VALIDADE:
            _MEMO.move_to_end(key)
            return hit[1]
    with open(path, "rb") as handle:
        before = _stamp(os.fstat(handle.fileno()))
        value = compute(handle)
        after = _stamp(os.fstat(handle.fileno()))
    if before == after and time.time_ns() - max(after[3], after[4]) > _RACY_NS:
        with _LOCK:
            _MEMO[key] = (after, value, time.monotonic())
            while len(_MEMO) > _MAX:
                _MEMO.popitem(last=False)
    return value


def file_sha256(path: Path) -> str:
    return _memo("sha256", path, lambda handle: hashlib.file_digest(handle, "sha256").hexdigest())


def read_json_shared(path: Path) -> Any:
    """Objeto compartilhado entre chamadas; tentar alterá-lo levanta TypeError."""
    return _memo("json", path, lambda handle: _congelar(json.loads(handle.read().decode("utf-8"))))

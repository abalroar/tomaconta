"""Hash e JSON memorizados pela identidade do arquivo (inode, tamanho, mtime, ctime)."""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable

_LOCK = threading.Lock()
_MEMO: "OrderedDict[tuple, tuple]" = OrderedDict()
_MAX = 256
_RACY_NS = 50_000_000  # escrita recente demais para o relógio do filesystem distinguir


def _stamp(st: os.stat_result) -> tuple:
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def _memo(kind: str, path: Path, compute: Callable[[Any], Any]) -> Any:
    key = (kind, os.fspath(path))
    stamp = _stamp(os.stat(path))
    with _LOCK:
        hit = _MEMO.get(key)
        if hit and hit[0] == stamp:
            _MEMO.move_to_end(key)
            return hit[1]
    with open(path, "rb") as handle:
        before = _stamp(os.fstat(handle.fileno()))
        value = compute(handle)
        after = _stamp(os.fstat(handle.fileno()))
    if before == after and time.time_ns() - max(after[3], after[4]) > _RACY_NS:
        with _LOCK:
            _MEMO[key] = (after, value)
            while len(_MEMO) > _MAX:
                _MEMO.popitem(last=False)
    return value


def file_sha256(path: Path) -> str:
    return _memo("sha256", path, lambda handle: hashlib.file_digest(handle, "sha256").hexdigest())


def read_json_shared(path: Path) -> Any:
    """Objeto compartilhado entre chamadas: somente leitura."""
    return _memo("json", path, lambda handle: json.loads(handle.read().decode("utf-8")))

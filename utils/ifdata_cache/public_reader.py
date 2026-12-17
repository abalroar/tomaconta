"""O Streamlit só lê versões. Apenas o processo no GitHub pode ativar dados."""
from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

from .official_store import LocalRevisionStore
from .public_data import install, read_pointer

ROOT = Path(__file__).resolve().parents[2]
MIRROR = ROOT / "data/cache/versoes_publicas"


def setting(key):
    try:
        value = st.secrets.get(key, "")
    except (FileNotFoundError, KeyError, RuntimeError):
        value = ""
    return str(value or os.environ.get(key) or "").strip()


def public_mode():
    # A ponte da AWS e a manutenção local têm seus próprios contratos de escrita.
    return not any(setting(k) for k in (
        "TOMACONTA_OFFICIAL_STORE_DIR", "TOMACONTA_UPDATE_API_URL", "TOMACONTA_UPDATE_API_TOKEN",
    )) and setting("TOMACONTA_LOCAL_MAINTENANCE") != "1"


def enabled():
    return setting("TOMACONTA_PUBLIC_UPDATES") != "0"


def actions_token():
    # Só habilitar a integração quando o responsável a configurar expressamente.
    return setting("TOMACONTA_ACTIONS_TOKEN")


@st.cache_resource(ttl=180, show_spinner=False)
def sync_public():
    # Uma única transferência por processo e revisão. Sessões concorrentes continuam
    # com a cópia fixada no início da renderização, mesmo depois de outra ativação.
    active = None
    try:
        store = LocalRevisionStore(MIRROR)
        active = store.current()
        pointer = read_pointer()
        if pointer:
            return install(store, pointer), None
        if active is None:
            return None, None
    except Exception:
        # Não incluir a resposta externa nem URLs temporárias na tela.
        pass
    if active:
        return active, "Não foi possível conferir a publicação mais recente. Mantivemos a última versão verificada."
    return None, "Não foi possível conferir a publicação mais recente. Você está consultando a base de referência do site."


def public_read():
    if not public_mode() or not enabled():
        return None, None
    if not (st.runtime.exists() or setting("TOMACONTA_PUBLIC_UPDATES") == "1" or setting("TOMACONTA_ADMIN_PASSWORD")
            or actions_token() or MIRROR.exists()):
        return None, None
    return sync_public()

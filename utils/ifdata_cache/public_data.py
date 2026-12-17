"""Formato público do Toma Conta. Este módulo não recebe credenciais de escrita."""
from __future__ import annotations

from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_STORED

import requests

REPO = "abalroar/tomaconta"
BRANCH = "dados-tomaconta"
WORKFLOW = "atualizar-base.yml"
FILE = "base.zip"
MAX_BYTES = 1_500_000_000
GROUPS = {
    "financeiro": ("Análise financeira", "IF.data, balanços, DRE, capital e carteiras"),
    "credito": ("Mercado de crédito", "Séries mensais do Banco Central"),
    "imobiliario": ("Mercado imobiliário", "Financiamento e garantias"),
    "pagamentos": ("Meios de pagamento", "Cartões, canais e transações"),
    "scr": ("Inadimplência", "SCR por produto, UF e porte"),
    "porte": ("Crédito por porte", "Segmentos S1 a S5"),
    "taxas": ("Taxas de juros", "Histórico por produto e instituição"),
}
SOURCES = {
    "credito": "mercado_credito_sgs", "imobiliario": "mercado_imobiliario",
    "pagamentos": "spb_meios_pagamento", "scr": "scr_data",
    "porte": "scr_segmento", "taxas": "taxas_juros_historico",
}
QUARTERLY = (
    "principal", "capital", "ativo", "passivo", "dre", "carteira_instrumentos",
    "carteira_pf", "carteira_pj", "principal_individual", "dre_individual",
)
REQUIRED = (*QUARTERLY, "critical_screens", "derived_metrics", "derived_metrics_individual",
            "bloprudencial", "balancete_individual", "cosif_4010", *SOURCES.values())


def digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def check_version(info: dict):
    if not (isinstance(info, dict) and info.get("schema") == 1
            and re.fullmatch(r"tc-base-[1-9]\d{0,19}-[1-9]\d{0,5}", str(info.get("version")))
            and re.fullmatch(r"[0-9a-f]{64}", str(info.get("sha256")))
            and type(info.get("sequence")) is int and info["sequence"] > 0
            and type(info.get("size")) is int and 0 < info["size"] <= MAX_BYTES):
        raise ValueError("Identificação da base inválida")


def restore_code(info):
    if not info or not info.get("previous"):
        return ""
    return f"restaurar {info['sequence']} de {info['version']} para {info['previous']}"


def _allowed(name: str) -> bool:
    if not isinstance(name, str) or len(name) > 220:
        return False
    return bool(re.fullmatch(
        r"data/cache/(?:[\w-]+/)+(?:[\w-]+\.(?:json|parquet)|\.[\w-]+\.parquet\.integrity\.json)"
        r"|data/bundled/conglomerados_reserva/\d{6}BLOPRUDENCIAL\.CSV", name))


def write_package(files: dict, target: Path) -> dict:
    if not files or any(not _allowed(key) for key in files):
        raise ValueError("O pacote deve conter apenas arquivos públicos das bases")
    # Parquet já tem compressão. ZIP_STORED limita o custo da leitura no Streamlit.
    with ZipFile(target, "x", compression=ZIP_STORED) as package:
        for logical, path in sorted(files.items()):
            package.write(path, logical)
    return {"sha256": digest(target), "size": target.stat().st_size}


def unpack(archive: Path, info: dict, root: Path) -> dict[str, Path]:
    """Verificar o pacote antes de criar qualquer arquivo, sempre em diretório vazio."""
    check_version(info)
    if archive.stat().st_size != info["size"] or digest(archive) != info["sha256"]:
        raise ValueError("O arquivo diverge da prévia aprovada")
    root.mkdir(parents=True, exist_ok=False)
    files = {}
    with ZipFile(archive) as package:
        entries = package.infolist()
        if (not 1 <= len(entries) <= 1024 or sum(i.file_size for i in entries) > MAX_BYTES
                or len({i.filename.casefold() for i in entries}) != len(entries)
                or any(not _allowed(i.filename) or i.compress_type != ZIP_STORED for i in entries)):
            raise ValueError("Inventário inválido")
        for entry in entries:
            path = root / entry.filename
            path.parent.mkdir(parents=True, exist_ok=True)
            with package.open(entry) as src, path.open("xb") as dst:
                shutil.copyfileobj(src, dst, length=1024 * 1024)
            files[entry.filename] = path
    return files


def download(url: str, target: Path, size: int, expected: str):
    if not 0 < size <= MAX_BYTES:
        raise ValueError("Tamanho fora do limite")
    with requests.get(url, stream=True, timeout=(8, 90)) as response:
        response.raise_for_status()
        with target.open("xb") as out:
            for block in response.iter_content(1024 * 1024):
                if out.tell() + len(block) > size:
                    raise ValueError("Download maior que o inventário")
                out.write(block)
    if target.stat().st_size != size or digest(target) != expected:
        raise ValueError("Falha na conferência do arquivo baixado")


def download_package(info: dict, path: Path):
    check_version(info)
    url = f"https://github.com/{REPO}/releases/download/{info['version']}/{FILE}"
    download(url, path, info["size"], info["sha256"])


def validate_read(manager) -> dict:
    from .diagnostics import build_read_diagnostics
    report = build_read_diagnostics(manager)
    missing = [k for k in REQUIRED if not report["caches"].get(k, {}).get("exists")]
    failed = [k for k, v in report["gates"].items() if not v["success"]]
    if missing or failed:
        raise ValueError("Falha na conferência de leitura de " + ", ".join(missing + failed))
    return report


def install(store, info: dict, *, fetch=download_package):
    """Não altera a revisão ativa até poder reler todas as bases em disco."""
    from .manager import CacheManager
    from .official_store import writable_cache_context

    check_version(info)
    active = store.current()
    previous = (active.manifest["metadata"].get("public") or {}) if active else {}
    if previous.get("sequence", 0) >= info["sequence"]:
        if previous["sequence"] == info["sequence"] and previous != info:
            raise ValueError("Conflito na numeração da publicação")
        return active
    parent = active.revision_id if active else None
    with TemporaryDirectory(prefix="tc-leitura-") as folder, writable_cache_context():
        path = Path(folder) / FILE
        fetch(info, path)
        files = unpack(path, info, Path(folder) / "dados")
        validate_read(CacheManager(Path(folder) / "dados"))
        # Uma queda entre stage e activate pode ter deixado esta cópia pronta.
        revision = f"{info['version']}_{info['sequence']}"
        if (store.revisions_dir / revision).exists():
            staged = store.get_revision(revision)
            if staged.manifest["metadata"].get("public") != info:
                raise ValueError("O pacote local pertence a outra publicação")
        else:
            staged = store.stage(files, parent_revision=parent, revision_id=revision, metadata={"public": info})
        return store.activate(staged.revision_id, expected_parent=parent, actor={"subject": "github-actions"})


def read_pointer():
    """A referência pública é pequena. Somente o publicador usa a API autenticada."""
    url = f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/ativa.json"
    result = requests.get(url, timeout=(4, 10))
    if result.status_code == 404:
        return None
    result.raise_for_status()
    info = json.loads(result.content)
    check_version(info)
    timestamp = datetime.fromisoformat(info["published"])
    if timestamp.tzinfo is None or info["group"] not in GROUPS:
        raise ValueError("Publicação sem data ou fonte válida")
    return info

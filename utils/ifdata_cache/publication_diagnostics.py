"""Conferência dos arquivos publicados para os caches registrados na aplicação."""
from __future__ import annotations

from collections import defaultdict
from typing import Callable

import requests

from .release_config import ReleaseConfig, build_release_base_url


def _inventory(payload: dict, tag: str) -> dict[str, dict]:
    if not isinstance(payload, dict) or not isinstance(payload.get("assets"), list):
        raise ValueError("Inventário de arquivos inválido")
    if payload.get("tag_name", tag) != tag:
        raise ValueError("Tag divergente no inventário")
    assets = {}
    for item in payload["assets"]:
        if (not isinstance(item, dict) or not item.get("name") or not isinstance(item.get("size"), int)
                or not item.get("state")):
            raise ValueError("Entrada inválida no inventário")
        if item["size"] > 0 and item.get("state") == "uploaded":
            assets[item["name"]] = item
    return assets


def _required_assets(cache, base_url, load):
    """Arquivos nativos do pacote remoto, independentemente da instalação local."""
    name = cache.config.nome
    if name not in {"taxas_juros_historico", "scr_data", "spb_meios_pagamento"}:
        return set()
    required = {f"{name}_manifest.json"}
    if name == "spb_meios_pagamento":
        manifest = load(f"{base_url}/{name}_manifest.json")
        datasets = manifest.get("datasets")
        paths = cache.dataset_paths()
        if not isinstance(datasets, dict) or not datasets or set(datasets) - set(paths):
            raise ValueError("Manifesto SPB inválido")
        required.update(f"{name}_{paths[key].name}" for key in datasets
                        if paths[key] != cache.arquivo_dados_runtime)
    else:
        required.update(f"{name}_{path.name}" for path in cache.dimension_paths().values())
        if name == "scr_data":
            metadata = load(f"{base_url}/{name}_metadata.json")
            years = metadata.get("anos_materializados")
            if not isinstance(years, list) or not years or any(
                not str(y).isdigit() or len(str(y)) != 4 for y in years
            ):
                raise ValueError("Anos do SCR inválidos")
            required.update(cache.annual_asset_name(y) for y in years)
    return required


def _published_cache(cache, assets, base_url, load):
    name = cache.config.nome
    parquet, pickle = f"{name}_dados.parquet", f"{name}_cache.pkl"
    data_name = pickle if pickle in assets and parquet not in assets else parquet
    required = {data_name, f"{name}_metadata.json"}
    if hasattr(type(cache), "manifest_path"):
        required.add(f"{name}_manifest.json")
    if required <= assets.keys():
        required.update(_required_assets(cache, base_url, load))
    missing = required - assets.keys()
    if missing:
        return {"exists": False, "message": "Arquivos ausentes na release: " + ", ".join(sorted(missing))}
    asset = assets[data_name]
    size = asset["size"]
    return {
        "exists": True,
        "size": f"{size / 1024**2:.1f} MB" if size > 1024**2 else f"{size / 1024:.1f} KB",
        "sha256": (asset.get("digest") or "").removeprefix("sha256:"),
        "dataset_hashes": {
            key: (assets[key].get("digest") or "").removeprefix("sha256:")
            for key in required if key != data_name and key.endswith(".parquet")
        },
    }


def _unknown(exc):
    status = getattr(getattr(exc, "response", None), "status_code", None)
    detail = f"HTTP {status}" if status else "resposta inválida ou indisponível"
    return {"exists": None, "message": f"Consulta ao GitHub sem confirmação ({detail})"}


def check_publications(manager, release: ReleaseConfig, load: Callable[[str], dict]) -> dict[str, dict]:
    """Uma consulta de inventário por destino, com resultado independente por pacote."""
    groups = defaultdict(list)
    for name in manager.listar_caches():
        cache = manager.get_cache(name)
        repo = getattr(cache, "release_repo", None) or release.repo
        tag = getattr(cache, "release_tag", None) or release.tag
        groups[repo, tag].append(name)

    records = {}
    for (repo, tag), names in groups.items():
        try:
            assets = _inventory(load(f"https://api.github.com/repos/{repo}/releases/tags/{tag}"), tag)
        except (requests.RequestException, ValueError, TypeError) as exc:
            for name in names:
                records[name] = {"repo": repo, "tag": tag, **_unknown(exc)}
            continue
        base_url = build_release_base_url(repo, tag)
        for name in names:
            try:
                result = _published_cache(manager.get_cache(name), assets, base_url, load)
            except (requests.RequestException, ValueError, TypeError, AttributeError) as exc:
                result = _unknown(exc)
            records[name] = {"repo": repo, "tag": tag, "manifest": "manifest.json" in assets, **result}
    return records


def cache_status(local: dict, remote: dict) -> str:
    if remote["exists"] is None:
        return "Publicação não verificada"
    if remote["exists"]:
        if not local.get("exists"):
            return "Somente na release"
        local_hashes = {"data": local.get("sha256"), **local.get("dataset_hashes", {})}
        remote_hashes = {"data": remote.get("sha256"), **remote.get("dataset_hashes", {})}
        if any(digest and remote_hashes.get(key) and digest != remote_hashes[key]
               for key, digest in local_hashes.items()):
            return "Dados diferentes da release"
        return "Publicado"
    if not local.get("exists"):
        return "Ausente"
    if local.get("origin") == "bundled":
        return "Incluído no app"
    return "Somente local"

"""Confere os bytes dos caches individuais contra o release publicado."""
from __future__ import annotations

from collections.abc import Mapping
from copy import copy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import pandas as pd
import requests

from .periodos import referencia
from .ifdata_cache.release_config import add_release_cache_buster
from .ifdata_cache.update_state import mutation_lock


INDIVIDUAL_CACHES = {"principal_individual", "derived_metrics_individual", "dre_individual"}
RELEASE_CHECKED_CACHES = INDIVIDUAL_CACHES | {"bloprudencial"}


def _file_sha256(path: Path) -> str | None:
    try:
        digest = sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def parquet_descriptor(name: str, info: Mapping) -> Mapping:
    """Resolve a mesma entrada do parquet para a chave de cache e para a validação."""
    asset = f"{name}_dados.parquet"
    descriptor = info
    files = info.get("files")
    if isinstance(files, Mapping):
        candidate = files.get("parquet") or files.get(asset) or files.get("dados.parquet")
        if isinstance(candidate, Mapping):
            descriptor = candidate
    elif isinstance(files, list):
        matches = [item for item in files if isinstance(item, Mapping)
                   and (item.get("asset_name") or item.get("name")) == asset]
        if len(matches) == 1:
            descriptor = matches[0]
    return descriptor


def _release_descriptor(cache, info: Mapping) -> tuple[str, str, int | None]:
    name = str(info.get("cache") or cache.config.nome)
    if name not in RELEASE_CHECKED_CACHES or name != cache.config.nome:
        raise ValueError("Manifesto não corresponde ao cache individual solicitado.")
    if info.get("exists") is False:
        raise ValueError(f"{name}: release sem fonte publicada.")
    asset = f"{name}_dados.parquet"
    descriptor = parquet_descriptor(name, info)
    expected = str(descriptor.get("sha256") or "").lower()
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError(f"{name}: SHA-256 do parquet ausente ou inválido no manifesto.")
    declared_asset = descriptor.get("asset_name") or descriptor.get("name")
    if declared_asset and declared_asset != asset:
        raise ValueError(f"{name}: nome do asset diverge do cache solicitado.")
    raw_size = descriptor.get("size_bytes", descriptor.get("size"))
    try:
        size = int(raw_size) if raw_size is not None else None
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name}: tamanho inválido no manifesto.") from exc
    if size is not None and size <= 0:
        raise ValueError(f"{name}: tamanho inválido no manifesto.")
    return asset, expected, size


def _matches_release(cache, current: Path, expected: str) -> bool:
    digest = _file_sha256(current)
    publication = cache._publication_metadata()
    active = json.loads(cache.arquivo_metadata.read_bytes()) if cache.arquivo_metadata.exists() else {}
    if expected in (publication.get("supersedes_sha256"), active.get("supersedes_sha256")):
        # Um recálculo sobre a base corrigida pode ter bytes próprios.
        trusted = (active.get("integridade") or {}).get("sha256") or active.get("sha256")
        if not digest or digest == expected or digest != trusted:
            raise ValueError(f"{cache.config.nome}: SHA-256 da revisão local diverge do publicado.")
        return True
    return digest == expected


def ensure_published_bloprudencial(cache, info: Mapping, release_base_url: str) -> bool:
    """Adota mês novo ou retificação do mês atual, preservando as decisões da revisão."""
    published = str(info.get("max_period_ref") or info.get("max_period") or "")
    if getattr(cache, "_official_snapshot", None) is not None or not re.fullmatch(r"\d{6}", published):
        return False
    with mutation_lock(cache.base_dir, owner={"cache_type": cache.config.nome}):
        cache._recover_local_transaction()
        current = cache.read_data_file
        local = pd.read_parquet(current, columns=["DATA_BASE"]).DATA_BASE.astype(str).max() if cache.existe_leitura() else ""
        if published < local:
            return False
        _, expected, _ = _release_descriptor(cache, info)
        if _matches_release(cache, current, expected):
            return False
        url = f"{str(release_base_url).rstrip('/')}/bloprudencial_metadata.json"
        response = requests.get(add_release_cache_buster(url, expected), timeout=60)
        response.raise_for_status()
        decisions = response.json().get("cosif_decisions") or []
        _ensure_individual_release_cache_locked(cache, info, release_base_url, extra_metadata={"cosif_decisions": decisions})
    return True


def ensure_published_individual_statements(cache, info: Mapping, release_base_url: str) -> bool:
    """O SHA cobre o parquet histórico inteiro. Leia apenas DATA_BASE para conferir os períodos."""
    from .ifdata_cache.balancete_individual import adopt_file, file_metadata

    published = str(info.get("max_period_ref") or info.get("max_period") or "")
    if getattr(cache, "_official_snapshot", None) is not None or not re.fullmatch(r"\d{6}", published):
        return False
    available = cache.available_periods()
    if available and published < available[-1]:
        return False
    expected = str(info.get("sha256") or "").lower()
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError(f"{cache.config.nome}: SHA-256 ausente no manifesto.")
    if _matches_release(cache, cache.read_data_file, expected):
        return False
    base = str(release_base_url).rstrip("/")
    with TemporaryDirectory(prefix="balancete-release-") as directory:
        data_path, metadata_path = Path(directory) / "dados.parquet", Path(directory) / "metadata.json"
        for path, asset in ((data_path, "dados.parquet"), (metadata_path, "metadata.json")):
            with requests.get(add_release_cache_buster(f"{base}/{cache.config.nome}_{asset}", expected), timeout=120, stream=True) as response:
                response.raise_for_status()
                with path.open("wb") as stream:
                    for chunk in response.iter_content(1024 * 1024):
                        stream.write(chunk)
        if _file_sha256(data_path) != expected:
            raise ValueError(f"{cache.config.nome}: SHA-256 recebido diverge do manifesto; fonte anterior preservada.")
        periods = file_metadata(data_path)["periodos"]
        metadata = json.loads(metadata_path.read_bytes())
        if not periods or periods[-1] != published or periods != sorted(metadata.get("periodos") or []):
            raise ValueError(f"{cache.config.nome}: competência do parquet diverge da publicação.")
        with mutation_lock(cache.base_dir, owner={"cache_type": cache.config.nome}):
            cache._recover_local_transaction()
            if not set(periods).issuperset(cache.available_periods()):
                raise ValueError(f"{cache.config.nome}: release não cobre as competências locais.")
            if _matches_release(cache, cache.read_data_file, expected):
                return False
            # A baseline do servidor de origem não identifica o bundle deste leitor.
            publication = cache._publication_metadata()
            if publication:
                metadata["baseline_publication_id"] = publication["publication_id"]
                metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
            adopt_file(cache, data_path, metadata_path)
    return True


def ensure_individual_release_cache(cache, info: Mapping, release_base_url: str, *, download_status=None) -> Path:
    """Valida a publicação ou a correção local que substitui aquela assinatura.

    Quantidade de linhas e última competência iguais não comprovam que o cache
    contém a revisão publicada. A comparação usa SHA-256 dos bytes do parquet.
    Falhas de rede, assinatura, leitura ou validação deixam a fonte anterior
    intacta e propagam erro; o consumidor deve bloquear esse recorte.
    """
    if getattr(cache, "_official_snapshot", None) is not None:
        from .ifdata_cache.official_store import OfficialStoreError

        if not isinstance(info, Mapping):
            raise ValueError("Manifesto do cache individual ausente.")
        _, expected, _ = _release_descriptor(cache, info)
        try:
            current = Path(cache.read_data_file)
        except (OfficialStoreError, OSError) as exc:
            raise ValueError(f"{cache.config.nome}: arquivo oficial ausente ou inválido.") from exc
        if _file_sha256(current) != expected:
            raise ValueError(f"{cache.config.nome}: arquivo oficial ausente ou SHA-256 divergente.")
        return current

    with mutation_lock(cache.base_dir, owner={"cache_type": cache.config.nome}):
        cache._recover_local_transaction()
        return _ensure_individual_release_cache_locked(cache, info, release_base_url, download_status=download_status)


def _ensure_individual_release_cache_locked(cache, info: Mapping, release_base_url: str, *, extra_metadata=None, download_status=None) -> Path:
    if not isinstance(info, Mapping):
        raise ValueError("Manifesto do cache individual ausente.")
    asset, expected, expected_size = _release_descriptor(cache, info)
    current = Path(cache.read_data_file)
    if _matches_release(cache, current, expected):
        return current

    published = referencia(info.get("max_period_ref") or info.get("max_period"))
    if current.exists() and cache.arquivo_metadata.exists():
        periods = json.loads(cache.arquivo_metadata.read_bytes()).get("periodos", [])
        if published and published < max(map(referencia, periods), default=""):
            raise ValueError(f"{cache.config.nome}: competência publicada anterior à local.")
    url = add_release_cache_buster(f"{str(release_base_url).rstrip('/')}/{asset}", expected)
    if download_status is not None:
        download_status.update(remote_forced=True, fallback_release_base=release_base_url)
    response = requests.get(url, timeout=120)
    response.raise_for_status()
    raw = response.content
    if sha256(raw).hexdigest() != expected:
        raise ValueError(f"{cache.config.nome}: SHA-256 recebido diverge do manifesto; fonte anterior preservada.")
    if expected_size is not None and len(raw) != expected_size:
        raise ValueError(f"{cache.config.nome}: tamanho recebido diverge do manifesto; fonte anterior preservada.")
    try:
        frame = pd.read_parquet(BytesIO(raw))
    except Exception as exc:
        raise ValueError(f"{cache.config.nome}: parquet do release ilegível; fonte anterior preservada.") from exc
    period_col = "DATA_BASE" if cache.config.nome == "bloprudencial" else (
        "Período" if "Período" in frame else "Periodo"
    )
    if published and period_col in frame and max(map(referencia, frame[period_col].unique()), default="") != published:
        raise ValueError(f"{cache.config.nome}: competência do parquet diverge da publicação.")
    if info.get("record_count") is not None and len(frame) != int(info["record_count"]):
        raise ValueError(f"{cache.config.nome}: quantidade de registros diverge do manifesto.")

    # O serializer pode mudar a assinatura de um parquet sem mudar seus dados.
    # Salva metadata/validação em staging e publica os bytes originais do asset.
    target = Path(cache.arquivo_dados_runtime)
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="individual-release-", dir=target.parent) as directory:
        staged = copy(cache)
        staged.cache_dir = Path(directory)
        result = staged.salvar_local(frame, fonte="github_releases_verified", manifest_sha256=expected,
            info_extra={"release_asset_sha256": expected, "release_asset_url": url})
        if not result.sucesso:
            raise ValueError(f"{cache.config.nome}: cache do release inválido: {result.mensagem}")
        metadata = json.loads(staged.arquivo_metadata_runtime.read_text(encoding="utf-8"))
        # A validação em staging usa o serializer local; a promoção conserva
        # os bytes assinados e gera a integridade correspondente ao asset original.
        metadata.pop("integridade", None)
        metadata["sha256"] = expected
        metadata["colunas"] = list(frame.columns)
        metadata["total_registros"] = len(frame)
        metadata.update(extra_metadata or {})
        publication_id = info.get("publication_id")
        if publication_id:
            metadata["publication_id"] = str(publication_id)
        # O asset conferido substitui a revisão bundled que está instalada.
        # A identidade dessa base vem do bundle local, e a cobertura precisa
        # permanecer completa para que a precedência selecione o novo runtime.
        bundled_publication = cache._publication_metadata()
        if bundled_publication:
            if not set(metadata.get("periodos", [])).issuperset(bundled_publication.get("periodos", [])):
                raise ValueError(f"{cache.config.nome}: release não cobre os períodos da base publicada; fonte anterior preservada.")
            metadata["baseline_publication_id"] = bundled_publication["publication_id"]
        candidate = Path(directory) / "release-original.parquet"
        candidate.write_bytes(raw)
        promoted = cache.salvar_arquivo_local(candidate, metadata)
        if not promoted.sucesso:
            raise ValueError(f"{cache.config.nome}: cache do release não foi ativado: {promoted.mensagem}")

    verified = Path(cache.read_data_file)
    if _file_sha256(verified) != expected:
        raise ValueError(f"{cache.config.nome}: precedência local não selecionou o parquet validado.")
    return verified

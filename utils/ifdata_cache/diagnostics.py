"""Diagnóstico operacional e gates de alinhamento dos caches."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import unicodedata
from typing import Any, Mapping, Optional, Sequence

import pandas as pd

from utils.periodos import ano_mes, referencia

from .release_config import ReleaseConfig, get_release_config


PLACEHOLDER_IF_PATTERN = re.compile(r"^\[IF\s+[A-Za-z0-9]+\]$", re.IGNORECASE)

DEFAULT_GATE_SPECS = {
    "snapshot_peers": {
        "label": "Snapshot/Peers",
        "caches": ["critical_screens"],
        "periodicity": "quarterly",
    },
    "rankings": {
        "label": "Rankings",
        "caches": ["principal", "capital"],
        "periodicity": "quarterly",
    },
    "dre_consolidado": {
        "label": "DRE Conglomerado",
        "caches": ["dre", "principal", "derived_metrics"],
        "periodicity": "quarterly",
    },
    "dre_individual": {
        "label": "DRE Individual",
        "caches": ["dre_individual", "principal_individual", "derived_metrics_individual"],
        "periodicity": "quarterly",
    },
}


def period_sort_key(periodo: Any) -> tuple[int, int, str]:
    texto = str(periodo or "").strip()
    if not texto:
        return (-1, -1, "")

    ano, mes = ano_mes(periodo)
    return (ano or 0, mes or 0, texto)


def normalize_period_reference(periodo: Any) -> str:
    texto = str(periodo or "").strip()
    if not texto:
        return ""
    ano, mes, _ = period_sort_key(texto)
    if ano <= 0 or mes <= 0:
        return texto
    return f"{ano}{mes:02d}"


def max_period_from_values(periodos: Sequence[Any] | None) -> str | None:
    if not periodos:
        return None
    valores = [str(periodo).strip() for periodo in periodos if str(periodo or "").strip()]
    if not valores:
        return None
    return max(valores, key=period_sort_key)


def load_json_file(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def max_period_from_metadata(metadata: Mapping[str, Any] | None) -> str | None:
    if not metadata:
        return None
    periodos = metadata.get("periodos")
    if isinstance(periodos, list):
        return max_period_from_values(periodos)
    extra = metadata.get("extra")
    if isinstance(extra, Mapping):
        for chave in ("periodos_materializados", "periodos_detectados"):
            valores = extra.get(chave)
            if isinstance(valores, list):
                return max_period_from_values(valores)
    return None


def sha256_file(path: Path) -> str | None:
    if not path.exists() or not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def find_placeholder_rows(
    df: pd.DataFrame | None,
    *,
    name_column: str = "Instituição",
    max_rows: int = 50,
) -> pd.DataFrame:
    if df is None or df.empty or name_column not in df.columns:
        return pd.DataFrame()
    mask = df[name_column].astype(str).str.match(PLACEHOLDER_IF_PATTERN, na=False)
    if not mask.any():
        return pd.DataFrame(columns=df.columns)
    return df.loc[mask].head(max_rows).copy()


def count_placeholder_names(
    df: pd.DataFrame | None,
    *,
    name_column: str = "Instituição",
) -> int:
    if df is None or df.empty or name_column not in df.columns:
        return 0
    return int(df[name_column].astype(str).str.match(PLACEHOLDER_IF_PATTERN, na=False).sum())


def collect_cache_diagnostics(
    manager,
    *,
    cache_names: Sequence[str] | None = None,
    release_config: ReleaseConfig | None = None,
    include_hashes: bool = False,
) -> dict[str, dict[str, Any]]:
    if manager is None:
        return {}

    release = release_config or get_release_config()
    cache_list = list(cache_names or manager.listar_caches())
    diagnostics: dict[str, dict[str, Any]] = {}

    for cache_name in cache_list:
        cache = manager.get_cache(cache_name)
        if cache is None:
            diagnostics[cache_name] = {
                "cache": cache_name,
                "exists": False,
                "message": "cache não configurado",
            }
            continue

        info = cache.get_info()
        metadata = load_json_file(cache.arquivo_metadata)
        max_period = max_period_from_metadata(metadata) or max_period_from_values(info.get("periodos") or [])
        diagnostics[cache_name] = {
            "cache": cache_name,
            "exists": bool(info.get("existe")),
            "source": metadata.get("fonte") or info.get("fonte") or "indisponível",
            "timestamp": metadata.get("timestamp_salvamento") or info.get("timestamp_salvamento"),
            "max_period": max_period,
            "max_period_ref": normalize_period_reference(max_period),
            "period_count": metadata.get("total_periodos") or info.get("total_periodos") or 0,
            "record_count": metadata.get("total_registros") or info.get("total_registros") or 0,
            "path": str(cache.arquivo_dados if cache.arquivo_dados.exists() else cache.arquivo_dados_pickle),
            "metadata_path": str(cache.arquivo_metadata),
            "sha256": (
                sha256_file(cache.arquivo_dados if cache.arquivo_dados.exists() else cache.arquivo_dados_pickle)
                if include_hashes
                else None
            ),
            "metadata_sha256": sha256_file(cache.arquivo_metadata) if include_hashes else None,
            "release_repo": release.repo,
            "release_tag": release.tag,
            "release_base_url": release.release_base_url,
        }
    return diagnostics


def _read_diagnostic(cache, *, check_periods: bool) -> dict[str, Any]:
    """Inspeciona a geração escolhida pelos leitores sem instalar ou baixar caches."""
    from .critical_screens import _critical_screens_runtime_schema_valid
    from .update_backend import CacheReadGeneration, inspect_read_generation

    official = cache._official_snapshot is not None
    if official and cache._official_presence() != "complete":
        return {"exists": False, "message": cache._official_unavailable().mensagem}

    # Os leitores de fatias também têm uma regra de precedência para bundles legados.
    if (not official and hasattr(type(cache), "read_metadata_file")
            and cache.bundled_data_file.is_file() and not cache._publication_metadata()):
        data, metadata_path = cache.read_data_file, cache.read_metadata_file
        cache._validate_file_identity(data, metadata_path)
    else:
        data, metadata_path = cache.coherent_read_paths()
    if not data.is_file():
        return {"exists": False, "message": "Arquivo de dados ausente"}
    if not metadata_path.is_file() or data.parent != metadata_path.parent:
        return {"exists": False, "message": "Metadados ausentes na mesma geração"}
    if data.suffix == ".pkl":
        return {"exists": False, "message": "Apenas pickle disponível, sem parquet para conferência"}

    generation = CacheReadGeneration(cache, paths=(data, metadata_path))
    metadata, rows, actual = inspect_read_generation(generation, for_display=True, read_periods=check_periods)
    if not rows or not metadata:
        raise ValueError("Dados ou metadados vazios")
    if cache.config.nome == "critical_screens" and not _critical_screens_runtime_schema_valid(metadata):
        raise ValueError("Versão incompatível do cache de Snapshot/Peers")
    periods = metadata.get("periodos") or []
    if not isinstance(periods, list):
        raise ValueError("Lista de períodos inválida")
    if check_periods:
        declared = {referencia(p) for p in periods}
        if not declared or "" in declared or declared != {referencia(p) for p in actual}:
            raise ValueError("Períodos ausentes, inválidos ou divergentes entre dados e metadados")

    integrity = metadata.get("integridade") or {}
    digest = integrity.get("sha256") or sha256_file(data)
    if metadata.get("sha256") and metadata["sha256"] != digest:
        raise ValueError("SHA-256 diverge dos metadados")
    maximum = max_period_from_metadata(metadata)
    record = {
        "exists": True,
        "origin": "official" if official else "bundled" if data.parent == cache.bundled_dir else "runtime",
        "source": metadata.get("fonte"),
        "timestamp": metadata.get("timestamp_salvamento"),
        "periods": periods,
        "max_period": maximum,
        "max_period_ref": referencia(maximum),
        "period_count": metadata.get("total_periodos", len(periods) or None),
        "record_count": rows,
        "sha256": digest,
    }
    if cache.config.nome == "scr_data" and not official:
        record["message"] = "Resumo disponível, detalhes anuais sob demanda"
    if cache.config.nome == "spb_meios_pagamento" and not official:
        # Uma extração de ATM, por exemplo, pode preservar o núcleo trimestral.
        record["dataset_hashes"] = {
            asset: sha256_file(path) for path, asset in generation.extra_release_assets()
            if path.suffix == ".parquet"
        }
    return record


def build_read_diagnostics(manager) -> dict[str, Any]:
    """Disponibilidade para as telas. A publicação continua usando build_runtime_manifest."""
    monitored = {name for spec in DEFAULT_GATE_SPECS.values() for name in spec["caches"]}
    records = {}
    for name in manager.listar_caches():
        cache = manager.get_cache(name)
        try:
            records[name] = _read_diagnostic(cache, check_periods=name in monitored)
        except (OSError, ValueError, TypeError, AttributeError, KeyError, IndexError, RuntimeError) as exc:
            # Uma geração com defeito não pode interromper a inspeção das demais.
            detail = str(exc) if isinstance(exc, ValueError) else "Falha ao conferir dados e metadados"
            records[name] = {"exists": False, "message": detail}
    return {"caches": records, "gates": evaluate_alignment_gates(records)}


def evaluate_alignment_gates(
    cache_records: Mapping[str, Mapping[str, Any]],
    *,
    gate_specs: Mapping[str, Mapping[str, Any]] | None = None,
    expected_periods: Mapping[str, str] | None = None,
) -> dict[str, dict[str, Any]]:
    specs = gate_specs or DEFAULT_GATE_SPECS
    expected = dict(expected_periods or {})
    output: dict[str, dict[str, Any]] = {}

    for gate_key, spec in specs.items():
        caches = list(spec.get("caches") or [])
        gate_records = {
            cache_name: dict(cache_records.get(cache_name) or {})
            for cache_name in caches
        }
        missing = [nome for nome, record in gate_records.items() if not record.get("exists")]
        actual_refs = {
            nome: record.get("max_period_ref") or ""
            for nome, record in gate_records.items()
        }
        actual_values = {
            valor
            for valor in actual_refs.values()
            if valor
        }
        unknown_periods = [name for name, value in actual_refs.items() if not value]
        expected_raw = expected.get(gate_key) or expected.get(spec.get("periodicity", ""))
        expected_ref = normalize_period_reference(expected_raw) if expected_raw else ""

        success = not missing and not unknown_periods and len(actual_values) == 1
        if expected_ref:
            success = success and actual_values == {expected_ref}

        if missing:
            message = f"caches ausentes: {', '.join(missing)}"
            if any(gate_records[name].get("message") for name in missing):
                message = "indisponíveis: " + ", ".join(
                    f"{name} ({gate_records[name].get('message', 'ausente')})" for name in missing
                )
        elif unknown_periods:
            message = "período máximo indisponível nas metadata locais: " + ", ".join(unknown_periods)
        elif len(actual_values) > 1:
            message = "desalinhado: períodos máximos diferentes entre caches"
        elif expected_ref and actual_values != {expected_ref}:
            atual = next(iter(actual_values))
            message = f"esperado {expected_ref}, encontrado {atual}"
        else:
            atual = next(iter(actual_values), "")
            message = f"alinhado em {atual}" if atual else "alinhado"

        output[gate_key] = {
            "label": spec.get("label", gate_key),
            "success": success,
            "expected_period": expected_raw or None,
            "expected_period_ref": expected_ref or None,
            "message": message,
            "caches": gate_records,
        }
    return output


def build_runtime_manifest(
    manager,
    *,
    cache_names: Sequence[str] | None = None,
    release_config: ReleaseConfig | None = None,
    expected_periods: Mapping[str, str] | None = None,
    include_hashes: bool = False,
) -> dict[str, Any]:
    release = release_config or get_release_config()
    cache_records = collect_cache_diagnostics(
        manager,
        cache_names=cache_names,
        release_config=release,
        include_hashes=include_hashes,
    )
    gates = evaluate_alignment_gates(cache_records, expected_periods=expected_periods)
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "release": release.to_dict(),
        "caches": cache_records,
        "gates": gates,
        "summary": {
            "total_caches": len(cache_records),
            "present_caches": sum(1 for record in cache_records.values() if record.get("exists")),
            "successful_gates": sum(1 for gate in gates.values() if gate.get("success")),
            "total_gates": len(gates),
        },
    }


def _normalize_schema_name(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    return "".join(char for char in text if not unicodedata.combining(char)).strip().lower()


def load_institution_pairs_for_diagnostic(cache_obj, *, batch_size: int = 65_536):
    """Lê só código/nome do parquet e deduplica a cada lote.

    Retorna ``(pares, coluna_codigo, coluna_nome, detalhe)``. Um fallback para
    pickle é deliberadamente bloqueado porque exigiria materializar o cache
    inteiro — justamente o comportamento que este leitor evita.
    """
    code_candidates = ("CodInst", "COD_INST", "cod_inst", "CODINST", "COD_CONGL", "cod_congl")
    name_candidates = ("Instituição", "NOME_INSTITUICAO", "NOME_CONGL", "Nome_Congl")
    try:
        parquet_path = getattr(cache_obj, "arquivo_dados", None)
    except (RuntimeError, OSError, ValueError, AttributeError):
        # A revisão oficial pode não incluir esta fonte.
        parquet_path = None
    pickle_path = getattr(cache_obj, "arquivo_dados_pickle", None)
    if parquet_path is None or not parquet_path.exists():
        reason = (
            "somente pickle disponível; leitura integral bloqueada para proteger memória"
            if pickle_path is not None and pickle_path.exists()
            else "parquet local ausente"
        )
        return pd.DataFrame(), None, None, {
            "carregado": False,
            "registros": 0,
            "coluna_codigo": "",
            "coluna_nome": "",
            "motivo": reason,
        }

    try:
        import pyarrow.parquet as pq

        parquet_file = pq.ParquetFile(parquet_path)
        schema_names = list(parquet_file.schema_arrow.names)

        def _resolve_schema(candidates: tuple[str, ...]) -> Optional[str]:
            for candidate in candidates:
                if candidate in schema_names:
                    return candidate
            normalized_candidates = [_normalize_schema_name(candidate) for candidate in candidates]
            for name in schema_names:
                if _normalize_schema_name(name) in normalized_candidates:
                    return name
            for name in schema_names:
                normalized_name = _normalize_schema_name(name)
                if any(candidate in normalized_name for candidate in normalized_candidates):
                    return name
            return None

        code_column = _resolve_schema(code_candidates)
        name_column = _resolve_schema(name_candidates)
        total_rows = int(parquet_file.metadata.num_rows)
        if not code_column or not name_column:
            return pd.DataFrame(), code_column, name_column, {
                "carregado": True,
                "registros": total_rows,
                "coluna_codigo": code_column or "",
                "coluna_nome": name_column or "",
                "motivo": "colunas obrigatórias ausentes para auditoria por código",
            }

        parts: list[pd.DataFrame] = []
        for batch in parquet_file.iter_batches(
            batch_size=max(1, int(batch_size)),
            columns=[code_column, name_column],
            use_threads=False,
        ):
            if batch.num_rows == 0:
                continue
            part = batch.to_pandas().drop_duplicates(subset=[code_column, name_column])
            if not part.empty:
                parts.append(part)

        pairs = (
            pd.concat(parts, ignore_index=True, copy=False)
            .drop_duplicates(subset=[code_column, name_column])
            .reset_index(drop=True)
            if parts
            else pd.DataFrame(columns=[code_column, name_column])
        )
        return pairs, code_column, name_column, {
            "carregado": not pairs.empty,
            "registros": total_rows,
            "coluna_codigo": code_column,
            "coluna_nome": name_column,
            "motivo": "" if not pairs.empty else "cache vazio",
        }
    except Exception as exc:
        return pd.DataFrame(), None, None, {
            "carregado": False,
            "registros": 0,
            "coluna_codigo": "",
            "coluna_nome": "",
            "motivo": f"falha na leitura projetada: {exc}",
        }

"""Disponibilidade na tela administrativa, inclusive no primeiro acesso ao app."""
import json
from pathlib import Path

import pandas as pd
import pytest

from utils.ifdata_cache import diagnostics
from utils.ifdata_cache.manager import CacheManager


ROOT = Path(__file__).resolve().parents[1]


def _bundle(cache):
    cache.bundled_dir.mkdir(parents=True)
    pd.DataFrame({"Período": ["3/2026"], "Valor": [42]}).to_parquet(cache.bundled_data_file, index=False)
    metadata = {"publication_id": "teste", "periodos": ["3/2026"], "total_registros": 1,
                "fonte": "teste", "timestamp_salvamento": "2026-12-12T21:27:00+00:00"}
    cache.bundled_metadata_file.write_text(json.dumps(metadata))
    return metadata


def test_cold_start_checks_all_four_groups_without_installing_caches(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("O diagnóstico não deve baixar arquivos ou carregar os DataFrames completos")

    monkeypatch.setattr("requests.get", forbidden)
    monkeypatch.setattr(pd, "read_parquet", forbidden)
    manager = CacheManager(tmp_path)
    (tmp_path / "data").mkdir(exist_ok=True)
    (tmp_path / "data/bundled").symlink_to(ROOT / "data/bundled", target_is_directory=True)
    result = diagnostics.build_read_diagnostics(manager)
    assert all(g["success"] for g in result["gates"].values()), result["gates"]
    for name in ("principal", "principal_individual", "cosif_4010", "spb_meios_pagamento"):
        record = result["caches"][name]
        assert record["exists"] and record["origin"] == "bundled", record
        assert not manager.get_cache(name).existe()
    assert not result["caches"]["taxas_juros"]["exists"]
    # A publicação continua exigindo a geração gravável das fontes atualizadas.
    assert not diagnostics.build_runtime_manifest(manager)["gates"]["rankings"]["success"]


@pytest.mark.parametrize("problem", [
    "sem_dados", "sem_metadata", "json", "sha", "parquet", "parcial", "contagem", "periodo", "inventado",
])
def test_missing_or_invalid_generation_does_not_pass_a_gate(tmp_path, problem):
    manager = CacheManager(tmp_path)
    cache = manager.get_cache("principal")
    meta = _bundle(cache)
    if problem == "sem_dados":
        cache.bundled_data_file.unlink()
    elif problem == "sem_metadata":
        cache.bundled_metadata_file.unlink()
        cache.cache_dir.mkdir(parents=True, exist_ok=True)
        cache.arquivo_metadata_runtime.write_text(json.dumps(meta))
    elif problem == "json":
        cache.bundled_metadata_file.write_text("{")
    elif problem == "parquet":
        cache.bundled_data_file.write_bytes(b"corrompido")
    else:
        meta.update({
            "sha": {"integridade": {"sha256": "errado"}},
            "parcial": {"extra": {"partial": True}},
            "contagem": {"total_registros": 2},
            "periodo": {"periodos": ["invalido"]},
            "inventado": {"periodos": ["4/2026"]},
        }[problem])
        cache.bundled_metadata_file.write_text(json.dumps(meta))
    result = diagnostics.build_read_diagnostics(manager)
    assert not result["caches"]["principal"]["exists"]
    assert result["caches"]["principal"]["message"]
    assert "principal" in result["gates"]["rankings"]["message"]


def test_read_diagnostics_follow_effective_version_and_show_misalignment(tmp_path):
    manager = CacheManager(tmp_path)
    cache = manager.get_cache("principal")
    _bundle(cache)
    cache.cache_dir.mkdir(parents=True, exist_ok=True)
    cache.arquivo_dados_runtime.write_bytes(b"obsoleto")
    cache.arquivo_metadata_runtime.write_text(json.dumps({"periodos": ["1/2026"]}))
    first = diagnostics.build_read_diagnostics(manager)["caches"]["principal"]
    assert first["origin"] == "bundled" and first["max_period_ref"] == "202609"
    data = pd.DataFrame({"Período": ["3/2026", "4/2026"], "Valor": [42, 45], "Instituição": ["Banco A"] * 2})
    assert cache.salvar_local(data, fonte="api").sucesso
    second = diagnostics.build_read_diagnostics(manager)["caches"]["principal"]
    assert second["origin"] == "runtime" and second["max_period_ref"] == "202612"
    assert second["source"] == "api" and second["record_count"] == 2
    gate = diagnostics.evaluate_alignment_gates({"principal": second, "capital": first})["rankings"]
    assert not gate["success"] and "desalinhado" in gate["message"]


def test_missing_native_file_is_not_masked_by_primary_parquet(tmp_path):
    manager = CacheManager(tmp_path)
    cache = manager.get_cache("spb_meios_pagamento")
    cache.bundled_dir.mkdir(parents=True)
    for path in (ROOT / "data/bundled/spb_meios_pagamento").iterdir():
        if path.name != "atm.parquet":
            (cache.bundled_dir / path.name).symlink_to(path)
    result = diagnostics.build_read_diagnostics(manager)
    assert not result["caches"]["spb_meios_pagamento"]["exists"]
    assert "atm.parquet" in result["caches"]["spb_meios_pagamento"]["message"]


def test_legacy_period_spelling_is_accepted_only_for_reading(tmp_path):
    from utils.ifdata_cache.update_backend import CacheReadGeneration, inspect_read_generation

    manager = CacheManager(tmp_path)
    cache = manager.get_cache("principal")
    _bundle(cache)
    pd.DataFrame({"Periodo": ["3/2026"]}).to_parquet(cache.bundled_data_file, index=False)
    assert diagnostics.build_read_diagnostics(manager)["caches"]["principal"]["exists"]
    with pytest.raises(ValueError, match="colunas obrigatórias"):
        inspect_read_generation(CacheReadGeneration(cache))

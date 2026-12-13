"""O fallback dos filtros de Peers e Snapshot deve respeitar a revisão individual."""

from hashlib import sha256
import json
from unittest.mock import Mock

import pandas as pd
import pytest

import app1
from utils.ifdata_cache.base import CacheResult
from utils.ifdata_cache.manager import CacheManager


def _frame(amount):
    periods = [f"{quarter}/{year}" for year in range(2023, 2027) for quarter in range(1, 5)][:13]
    return pd.DataFrame({
        "CodInst": "60701190", "Instituição": "ITAÚ UNIBANCO S.A.",
        "Período": periods, "Ativo Total": amount,
    })


def _release(monkeypatch, tmp_path, expected, received):
    manager = CacheManager(tmp_path)
    cache = manager.get_cache("principal_individual")
    monkeypatch.setattr(app1, "get_cache_manager", lambda: manager)
    manifest = {"caches": {"principal_individual": {
        "sha256": sha256(expected).hexdigest(), "record_count": 13,
    }}}
    monkeypatch.setattr(app1, "_carregar_manifest_release_cache", lambda url: manifest)
    get = Mock(return_value=Mock(content=received))
    monkeypatch.setattr(app1.requests, "get", get)
    return manager, cache, get


def _context(tmp_path):
    return app1._get_peers_individual_filters_context(
        str(tmp_path), expected_period_count=13, expected_record_count=13,
    )


@pytest.mark.parametrize("source", ["parquet", "cache_local", "ausente"])
def test_filtros_rejeitam_parquet_de_mesma_cobertura_com_assinatura_divergente(monkeypatch, tmp_path, source):
    expected = _frame(2).to_parquet(index=False)
    received = _frame(1).to_parquet(index=False)
    manager, cache, _ = _release(monkeypatch, tmp_path, expected, received)
    incomplete = _frame(3).tail(4)
    if source == "parquet":
        assert cache.salvar_local(incomplete).sucesso
    elif source == "cache_local":
        monkeypatch.setattr(cache, "carregar_local", lambda: CacheResult(True, "local", dados=incomplete))
    generic = Mock(return_value=CacheResult(True, "sem verificação", dados=_frame(1)))
    monkeypatch.setattr(manager, "carregar", generic)
    path = cache.arquivo_dados_runtime
    before = path.read_bytes() if path.exists() else None

    result = _context(tmp_path)

    assert not result["bancos_todos"] and "SHA-256" in result["erro"]
    generic.assert_not_called()
    assert (path.read_bytes() if path.exists() else None) == before


def test_filtros_nao_recuperam_release_substituida_se_cadastro_local_falhar(monkeypatch, tmp_path):
    previous = _frame(1).to_parquet(index=False)
    _, cache, get = _release(monkeypatch, tmp_path, previous, previous)
    current = _frame(2).assign(Instituição="[IF 60701190]")
    raw = current.to_parquet(index=False)
    cache.bundled_dir.mkdir(parents=True, exist_ok=True)
    cache.bundled_data_file.write_bytes(raw)
    cache.bundled_metadata_file.write_text(json.dumps({
        "publication_id": "auditoria", "periodos": current["Período"].tolist(),
        "sha256": sha256(raw).hexdigest(), "supersedes_sha256": sha256(previous).hexdigest(),
    }))

    result = _context(tmp_path)

    assert not result["bancos_todos"] and result["erro"]
    get.assert_not_called()
    assert not cache.arquivo_dados_runtime.exists()


def test_filtros_recuperam_revisao_valida_preservando_bytes_publicados(monkeypatch, tmp_path):
    published = _frame(2).to_parquet(index=False, compression="gzip")
    _, cache, get = _release(monkeypatch, tmp_path, published, published)
    assert cache.salvar_local(_frame(1).tail(4)).sucesso

    result = _context(tmp_path)

    assert len(result["bancos_todos"]) == 1 and len(result["periodos_disponiveis"]) == 13
    get.assert_called_once()
    assert cache.read_data_file.read_bytes() == published

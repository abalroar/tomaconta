from hashlib import sha256
import json
from types import SimpleNamespace

import pandas as pd
import pytest

import app1
from utils.ifdata_cache.base import CacheResult
from utils.ifdata_cache.institutions import canonicalize_institution_history
from utils.ifdata_cache.manager import CacheManager
from tests.fonte_telas import fonte_tela


ITAU_CATALOG = {
    "ITAU PRUDENCIAL": "ITAU - PRUDENCIAL",
    "ITAU UNIBANCO": "ITAU - PRUDENCIAL",
}


def _itau_history() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Instituição": [
                "Itau Unibanco",
                "Itau Unibanco",
                "Itau Unibanco",
                "ITAU - PRUDENCIAL",
                "ITAU - PRUDENCIAL",
            ],
            "Período": ["1/2025", "2/2025", "3/2025", "4/2025", "1/2026"],
            "CodInst": ["C0080099"] * 5,
            "C1": [10.0] * 5,
            "C2": [10.0] * 5,
            "C3": [10.0] * 5,
            "C4": [10.0] * 5,
            "C5": [50.0] * 5,
            "Carteira não Informada ou não se Aplica": [0.0] * 5,
            "Total Exterior": [0.0] * 5,
            "Total não Individualizado": [0.0] * 5,
            "Total Geral": [100.0, 110.0, 120.0, 130.0, 140.0],
            "Inadimplência": [2.0, 2.1, 2.2, 2.3, 2.4],
            "Ativos problemáticos": [3.0, 3.1, 3.2, 3.3, 3.4],
        }
    )


def test_canonical_history_unifies_itau_and_exposes_all_quarters():
    raw = pd.concat(
        [
            _itau_history(),
            pd.DataFrame(
                {
                    "Instituição": ["COOPERATIVA DE CRÉDITO DE ITAÚNA"],
                    "Período": ["1/2025"],
                    "CodInst": ["999"],
                    "Total Geral": [5.0],
                }
            ),
        ],
        ignore_index=True,
    )

    out = canonicalize_institution_history(raw, catalog_map=ITAU_CATALOG)
    itau = out[out["Instituição"].eq("ITAU - PRUDENCIAL")]

    assert len(out) == len(raw)
    assert sorted(itau["Período"].tolist()) == [
        "1/2025",
        "1/2026",
        "2/2025",
        "3/2025",
        "4/2025",
    ]
    assert set(itau["InstituiçãoRaw"]) == {"Itau Unibanco", "ITAU - PRUDENCIAL"}
    assert "COOPERATIVA DE CRÉDITO DE ITAÚNA" in set(out["Instituição"])
    assert not out.duplicated(["Instituição", "Período"]).any()


def test_canonical_history_resolves_collision_deterministically_and_reports_it():
    raw = pd.DataFrame(
        {
            "Instituição": ["Itau Unibanco", "ITAU - PRUDENCIAL"],
            "Período": ["4/2025", "4/2025"],
            "CodInst": [None, "C0080099"],
            "Total Geral": [100.0, 200.0],
            "C1": [90.0, 180.0],
        }
    )

    out = canonicalize_institution_history(raw, catalog_map=ITAU_CATALOG)

    assert len(out) == 1
    assert out.iloc[0]["Instituição"] == "ITAU - PRUDENCIAL"
    assert out.iloc[0]["InstituiçãoRaw"] == "ITAU - PRUDENCIAL"
    assert out.iloc[0]["Total Geral"] == 200.0
    assert out.attrs["institution_identity_collision_count"] == 1
    assert out.attrs["institution_identity_collision_keys"] == [
        ("ITAU - PRUDENCIAL", "4/2025")
    ]


def test_carteira_loader_replaces_old_release_with_pinned_curated_asset(monkeypatch, tmp_path):
    old_data = _itau_history().query("`Período` != '1/2026'").copy()
    old_path = tmp_path / "dados.parquet"
    old_path.write_bytes(b"old-v2-asset")

    class FakeCache:
        arquivo_dados = old_path

        def existe(self):
            return True

        def carregar_local(self):
            return CacheResult(
                sucesso=True,
                mensagem="old local",
                dados=old_data,
                metadata={"periodos": old_data["Período"].tolist()},
                fonte="cache_local",
            )

        def salvar_local(self, dados, fonte="desconhecida", info_extra=None):
            return CacheResult(
                sucesso=True,
                mensagem="saved",
                dados=dados,
                metadata={"periodos": dados["Período"].tolist()},
                fonte=fonte,
            )

    class FakeManager:
        cache = FakeCache()

        def get_cache(self, cache_name):
            assert cache_name == "carteira_instrumentos"
            return self.cache

    calls = []

    def fake_download(cache_name, release_base_url, *, expected_sha256=""):
        calls.append((cache_name, release_base_url, expected_sha256))
        current = _itau_history()
        return CacheResult(
            sucesso=True,
            mensagem="curated",
            dados=current,
            metadata={"sha256": expected_sha256},
            fonte="github_releases_fallback",
        )

    monkeypatch.setattr(app1, "get_cache_manager", lambda: FakeManager())
    monkeypatch.setattr(app1, "_baixar_cache_release_base_cache", fake_download)
    monkeypatch.setattr(
        app1,
        "canonicalize_institution_history",
        lambda frame, base_dir=None: canonicalize_institution_history(frame, catalog_map=ITAU_CATALOG),
    )
    manifest = {
        "expected_periods": {"quarterly": "1/2026"},
        "caches": {
            "carteira_instrumentos": {
                "max_period": "1/2026",
                "max_period_ref": "202603",
                "period_count": 5,
                "sha256": "abc123",
            }
        },
    }

    out, status = app1._load_carteira_4966_data_impl(manifest)

    assert calls == [
        (
            "carteira_instrumentos",
            app1._CARTEIRA_4966_RELEASE_BASE_URL,
            "abc123",
        )
    ]
    assert status["valid"] is True
    assert status["integrity_verified"] is True
    assert sorted(out.loc[out["Instituição"].eq("ITAU - PRUDENCIAL"), "Período"]) == [
        "1/2025",
        "1/2026",
        "2/2025",
        "3/2025",
        "4/2025",
    ]


def test_carteira_release_token_changes_with_manifest_digest():
    manifest_a = {
        "generated_at_utc": "2026-07-10T00:00:00Z",
        "caches": {
            "carteira_instrumentos": {
                "sha256": "sha-a",
                "max_period_ref": "202603",
                "period_count": 5,
            }
        },
    }
    manifest_b = {
        **manifest_a,
        "caches": {
            "carteira_instrumentos": {
                **manifest_a["caches"]["carteira_instrumentos"],
                "sha256": "sha-b",
            }
        },
    }

    assert app1._carteira_4966_release_token(manifest_a) != app1._carteira_4966_release_token(manifest_b)


def test_carteira_release_token_changes_with_ativo_digest():
    manifest_a = {
        "generated_at_utc": "2026-07-14T00:00:00Z",
        "caches": {
            "carteira_instrumentos": {"sha256": "carteira-sha"},
            "ativo": {
                "sha256": "ativo-sha-a",
                "max_period_ref": "202603",
                "period_count": 45,
            },
        },
    }
    manifest_b = {
        **manifest_a,
        "caches": {
            **manifest_a["caches"],
            "ativo": {
                **manifest_a["caches"]["ativo"],
                "sha256": "ativo-sha-b",
            },
        },
    }

    assert app1._carteira_4966_release_token(manifest_a) != app1._carteira_4966_release_token(manifest_b)


def test_carteira_ativo_loader_replaces_stale_local_asset(monkeypatch, tmp_path):
    stale_path = tmp_path / "dados.parquet"
    stale_path.write_bytes(b"ativo-local-sem-mar-26")
    stale_data = pd.DataFrame(
        {
            "Instituição": ["ITAU - PRUDENCIAL"],
            "Período": ["4/2025"],
            "CodInst": ["C0080099"],
        }
    )
    current_data = pd.DataFrame(
        {
            "Instituição": ["ITAU - PRUDENCIAL", "ITAU - PRUDENCIAL"],
            "Período": ["4/2025", "1/2026"],
            "CodInst": ["C0080099", "C0080099"],
        }
    )
    saved = []

    class FakeCache:
        arquivo_dados = stale_path

        def existe(self):
            return True

        def carregar_local(self):
            return CacheResult(True, "stale", stale_data, fonte="cache_local")

        def salvar_local(self, dados, fonte="desconhecida", info_extra=None):
            saved.append((dados.copy(), fonte))
            return CacheResult(True, "saved", dados, fonte=fonte)

    class FakeManager:
        cache = FakeCache()

        def get_cache(self, cache_name):
            assert cache_name == "ativo"
            return self.cache

    calls = []

    def fake_download(cache_name, release_base_url, *, expected_sha256=""):
        calls.append((cache_name, release_base_url, expected_sha256))
        return CacheResult(
            True,
            "release atual",
            current_data,
            metadata={"sha256": expected_sha256},
            fonte="github_releases_fallback",
        )

    monkeypatch.setattr(app1, "get_cache_manager", lambda: FakeManager())
    monkeypatch.setattr(app1, "_baixar_cache_release_base_cache", fake_download)
    manifest = {
        "caches": {
            "ativo": {
                "sha256": "digest-ativo-atual",
                "max_period_ref": "202603",
                "period_count": 45,
            }
        }
    }

    out, status = app1._load_carteira_4966_ativo_periods_impl(
        manifest,
        ("1/2026",),
    )

    assert calls == [
        (
            "ativo",
            app1._CARTEIRA_4966_RELEASE_BASE_URL,
            "digest-ativo-atual",
        )
    ]
    assert len(saved) == 1
    assert out["Período"].tolist() == ["1/2026"]
    assert status == {
        "valid": True,
        "integrity_verified": True,
        "source": "github_releases_fallback",
    }


def test_cached_loader_uses_the_manifest_that_created_its_release_token(monkeypatch):
    manifest = {
        "generated_at_utc": "2026-07-14T00:00:00Z",
        "caches": {"carteira_instrumentos": {"sha256": "pinned-digest"}},
    }
    captured = []

    def unexpected_manifest_fetch(*args, **kwargs):
        raise AssertionError("the cached loader must not fetch the manifest again")

    def fake_load(received_manifest):
        captured.append(received_manifest)
        return "loaded", {"valid": True}

    monkeypatch.setattr(app1, "_carregar_manifest_release_cache", unexpected_manifest_fetch)
    monkeypatch.setattr(app1, "_load_carteira_4966_data_impl", fake_load)
    app1.load_carteira_4966_data.clear()
    try:
        result = app1.load_carteira_4966_data(
            app1._carteira_4966_release_token(manifest),
            json.dumps(manifest, sort_keys=True),
        )
    finally:
        app1.load_carteira_4966_data.clear()

    assert result == ("loaded", {"valid": True})
    assert captured == [manifest]


def test_curated_download_rejects_asset_with_wrong_digest(monkeypatch):
    class FakeResponse:
        status_code = 200
        content = b"corrupted-parquet"

    monkeypatch.setattr(app1.requests, "get", lambda *args, **kwargs: FakeResponse())

    result = app1._baixar_cache_release_base_cache(
        "carteira_instrumentos",
        app1._CARTEIRA_4966_RELEASE_BASE_URL,
        expected_sha256="not-the-received-digest",
    )

    assert result.sucesso is False
    assert "integridade inválida" in result.mensagem


def test_carteira_loader_keeps_valid_local_cache_when_it_is_newer_than_release(
    monkeypatch,
    tmp_path,
):
    local_data = pd.concat(
        [
            _itau_history(),
            pd.DataFrame(
                {
                    "Instituição": ["ITAU - PRUDENCIAL"],
                    "Período": ["2/2026"],
                    "CodInst": ["C0080099"],
                    "Total Geral": [150.0],
                }
            ),
        ],
        ignore_index=True,
    )
    local_path = tmp_path / "dados.parquet"
    local_path.write_bytes(b"new-local-api-cache")

    class FakeCache:
        arquivo_dados = local_path

        def existe(self):
            return True

        def carregar_local(self):
            return CacheResult(
                sucesso=True,
                mensagem="new local",
                dados=local_data,
                metadata={"periodos": local_data["Período"].tolist()},
                fonte="api",
            )

    class FakeManager:
        cache = FakeCache()

        def get_cache(self, cache_name):
            assert cache_name == "carteira_instrumentos"
            return self.cache

    def unexpected_download(*args, **kwargs):
        raise AssertionError("download should not run")

    monkeypatch.setattr(app1, "get_cache_manager", lambda: FakeManager())
    monkeypatch.setattr(
        app1,
        "_baixar_cache_release_base_cache",
        unexpected_download,
    )
    monkeypatch.setattr(
        app1,
        "canonicalize_institution_history",
        lambda frame, base_dir=None: canonicalize_institution_history(frame, catalog_map=ITAU_CATALOG),
    )
    manifest = {
        "expected_periods": {"quarterly": "1/2026"},
        "caches": {
            "carteira_instrumentos": {
                "max_period": "1/2026",
                "max_period_ref": "202603",
                "period_count": 5,
                "sha256": "release-digest",
            }
        },
    }

    out, status = app1._load_carteira_4966_data_impl(manifest)

    assert status["valid"] is True
    assert status["local_ref"] == "202606"
    assert status["integrity_verified"] is False
    assert "mais recente" in status["warning"]
    assert "2/2026" in set(out["Período"])


def test_manifest_outage_does_not_accept_an_incomplete_local_cache(monkeypatch, tmp_path):
    incomplete_data = _itau_history().query("`Período` == '4/2025'").copy()
    local_path = tmp_path / "dados.parquet"
    local_path.write_bytes(b"incomplete-local-cache")

    class FakeCache:
        arquivo_dados = local_path

        def existe(self):
            return True

        def carregar_local(self):
            return CacheResult(
                sucesso=True,
                mensagem="incomplete local",
                dados=incomplete_data,
                metadata={"periodos": incomplete_data["Período"].tolist()},
                fonte="cache_local",
            )

    class FakeManager:
        def get_cache(self, cache_name):
            assert cache_name == "carteira_instrumentos"
            return FakeCache()

    monkeypatch.setattr(app1, "get_cache_manager", lambda: FakeManager())
    monkeypatch.setattr(
        app1,
        "_baixar_cache_release_base_cache",
        lambda *args, **kwargs: CacheResult(False, "release unavailable", fonte="nenhum"),
    )

    out, status = app1._load_carteira_4966_data_impl({"_erro": "manifest timeout"})

    assert out is None
    assert status["valid"] is False
    assert status["missing_required_periods"] == ["202503", "202506", "202509", "202603"]


def test_carteira_status_rejects_incomplete_required_metric_coverage():
    incomplete_data = _itau_history()
    incomplete_data.loc[
        incomplete_data["Período"].eq("1/2025"),
        "Inadimplência",
    ] = pd.NA
    incomplete_data.loc[
        incomplete_data["Período"].eq("2/2025"),
        "Ativos problemáticos",
    ] = pd.NA
    manifest = {
        "caches": {
            "carteira_instrumentos": {
                "max_period_ref": "202603",
                "period_count": 5,
            }
        }
    }

    status = app1._carteira_4966_result_status(
        CacheResult(
            sucesso=True,
            mensagem="cache incompleto",
            dados=incomplete_data,
            fonte="cache_local",
        ),
        manifest,
    )

    assert status["valid"] is False
    assert status["missing_required_periods"] == []
    assert status["incomplete_metric_periods"] == {
        "Inadimplência": ["202503"],
        "Ativos problemáticos": ["202506"],
    }
    assert status["metric_coverage"]["Inadimplência"]["202503"] == {
        "valid_rows": 0,
        "total_rows": 1,
        "eligible_rows": 1,
        "coverage_ratio": 0.0,
    }


def test_carteira_status_accepts_residual_missing_metrics_in_registered_entities():
    rows = []
    for period in ("1/2025", "2/2025", "3/2025", "4/2025", "1/2026"):
        for index in range(20):
            rows.append(
                {
                    "Instituição": f"Banco {index}",
                        "Período": period,
                        "CodInst": f"C{index:07d}",
                        "C1": 10.0,
                        "C2": 10.0,
                        "C3": 10.0,
                        "C4": 10.0,
                        "C5": 50.0,
                        "Carteira não Informada ou não se Aplica": 0.0,
                        "Total Exterior": 0.0,
                        "Total não Individualizado": 0.0,
                        "Total Geral": 100.0,
                    "Inadimplência": None if index == 0 else 2.0,
                    "Ativos problemáticos": None if index == 0 else 3.0,
                }
            )
    data = pd.DataFrame(rows)
    manifest = {
        "caches": {
            "carteira_instrumentos": {
                "max_period_ref": "202603",
                "period_count": 5,
            }
        }
    }

    status = app1._carteira_4966_result_status(
        CacheResult(True, "cache com N/D residual", data, fonte="cache_local"),
        manifest,
    )

    assert status["valid"] is True
    assert status["incomplete_metric_periods"] == {}
    assert status["metric_coverage"]["Inadimplência"]["202503"]["coverage_ratio"] == 0.95


def test_newer_local_cache_with_a_historical_gap_is_rejected(monkeypatch, tmp_path):
    gapped_data = pd.concat(
        [
            _itau_history().query("`Período` != '1/2025'"),
            pd.DataFrame(
                {
                    "Instituição": ["ITAU - PRUDENCIAL"],
                    "Período": ["2/2026"],
                    "CodInst": ["C0080099"],
                    "Total Geral": [150.0],
                }
            ),
        ],
        ignore_index=True,
    )
    local_path = tmp_path / "dados.parquet"
    local_path.write_bytes(b"newer-but-gapped-cache")

    class FakeCache:
        arquivo_dados = local_path

        def existe(self):
            return True

        def carregar_local(self):
            return CacheResult(
                sucesso=True,
                mensagem="gapped local",
                dados=gapped_data,
                metadata={"periodos": gapped_data["Período"].tolist()},
                fonte="api",
            )

    class FakeManager:
        def get_cache(self, cache_name):
            assert cache_name == "carteira_instrumentos"
            return FakeCache()

    manifest = {
        "caches": {
            "carteira_instrumentos": {
                "max_period_ref": "202603",
                "period_count": 5,
                "sha256": "release-digest",
            }
        }
    }
    monkeypatch.setattr(app1, "get_cache_manager", lambda: FakeManager())
    monkeypatch.setattr(
        app1,
        "_baixar_cache_release_base_cache",
        lambda *args, **kwargs: CacheResult(False, "release unavailable", fonte="nenhum"),
    )

    out, status = app1._load_carteira_4966_data_impl(manifest)

    assert out is None
    assert status["valid"] is False
    assert status["local_ref"] == "202606"
    assert status["local_period_count"] == 5
    assert status["missing_required_periods"] == ["202503"]


def test_cache_manager_canonicalizes_carteira_before_persisting(monkeypatch, tmp_path):
    captured = {}

    class FakeCache:
        config = SimpleNamespace(nome="carteira_instrumentos")

        def salvar_local(self, dados, fonte="desconhecida", info_extra=None):
            captured["dados"] = dados.copy()
            return CacheResult(True, "saved", dados=dados, fonte=fonte)

    def fake_canonicalize(frame, *, base_dir=None, **kwargs):
        captured["base_dir"] = base_dir
        out = frame.copy()
        out["Instituição"] = "NOME CANÔNICO"
        return out

    monkeypatch.setattr(
        "utils.ifdata_cache.institutions.canonicalize_institution_history",
        fake_canonicalize,
    )
    manager = object.__new__(CacheManager)
    manager.base_dir = tmp_path

    manager._salvar_parcial(
        cache=FakeCache(),
        dados_novos=[_itau_history().iloc[:1]],
        dados_existentes=None,
        modo="overwrite",
        info="test",
    )

    assert captured["base_dir"] == tmp_path
    assert captured["dados"]["Instituição"].tolist() == ["NOME CANÔNICO"]


def test_carteira_route_uses_new_pdd_model_and_ativo_dependency():
    route_source = fonte_tela("Carteira 4.966")

    assert app1.CACHE_DEPENDENCIAS_POR_ABA["Carteira 4.966"] == [
        "carteira_instrumentos",
        "ativo",
    ]
    assert "build_carteira_4966_model" in route_source
    assert "load_carteira_4966_ativo_periods" in route_source
    assert "render_carteira_4966_html" in route_source
    assert "carteira_4966_quality_issue_message" in route_source
    assert "Ativos Problemáticos" not in route_source


@pytest.mark.parametrize("name", ["carteira_instrumentos", "ativo"])
@pytest.mark.parametrize("generic", [False, True], ids=["carteira", "generico"])
def test_same_period_reissue_is_verified_once(tmp_path, monkeypatch, name, generic):
    manager = CacheManager(tmp_path)
    monkeypatch.setattr(app1, "get_cache_manager", lambda: manager)
    cache = manager.get_cache(name)
    frame = _itau_history()
    metric = "Inadimplência"
    if name == "ativo":
        frame = frame[["Instituição", "Período", "CodInst"]].copy()
        metric = "Provisão"
        frame[metric] = 2.4
    assert cache.salvar_local(frame, fonte="api").sucesso
    revised = frame.copy()
    revised[metric] = 3.0
    # A serialização local pode diferir dos bytes do asset.
    asset = revised.to_parquet(index=False, compression="gzip")
    entry = {"sha256": sha256(asset).hexdigest(), "max_period_ref": "202603", "period_count": 5}
    manifest = {"caches": {name: entry}, "release": {"release_base_url": "https://invalid.local"}}
    downloads = []

    def get(url, **kwargs):
        downloads.append(url)
        return SimpleNamespace(status_code=200, content=asset)

    monkeypatch.setattr(app1.requests, "get", get)
    for attempt in range(2):
        if generic:
            result, status = app1._carregar_cache_com_freshness(manager, name, manifest)
            assert result.sucesso, result.mensagem
            assert status["remote_forced"] == (attempt == 0)
            data = result.dados
        else:
            if name == "ativo":
                data, status = app1._load_carteira_4966_ativo_periods_impl(manifest, ["1/2026"])
            else:
                data, status = app1._load_carteira_4966_data_impl(manifest)
            assert status["valid"] and status["integrity_verified"], status.get("error")
        assert data[metric].eq(3.0).all()
        assert len(downloads) == 1
    assert cache.carregar_local().dados[metric].eq(3.0).all()


@pytest.mark.parametrize("generic", [False, True])
def test_ativo_older_manifest_does_not_replace_local_data(tmp_path, monkeypatch, generic):
    manager = CacheManager(tmp_path)
    monkeypatch.setattr(app1, "get_cache_manager", lambda: manager)
    cache = manager.get_cache("ativo")
    frame = _itau_history().assign(Provisão=42.0)
    assert cache.salvar_local(frame, fonte="api").sucesso
    manifest = {"caches": {"ativo": {"sha256": "a"*64, "max_period_ref": "202512"}},
                "release": {"release_base_url": "https://invalid.local"}}
    monkeypatch.setattr(app1.requests, "get", lambda *a, **kw: pytest.fail("recuo"))
    if generic:
        result, status = app1._carregar_cache_com_freshness(manager, "ativo", manifest)
        assert result.sucesso and not status["remote_forced"]
        data = result.dados
    else:
        data, status = app1._load_carteira_4966_ativo_periods_impl(manifest, ["1/2026"])
        assert status["valid"] and not status["integrity_verified"]
    assert status["warning"]
    assert data["Provisão"].eq(42.0).all()


def test_generic_signed_manifest_without_url_rejects_wrong_asset(tmp_path, monkeypatch):
    manager = CacheManager(tmp_path)
    cache = manager.get_cache("ativo")
    assert cache.salvar_local(_itau_history().assign(Provisão=42.0), fonte="api").sucesso
    original = cache.arquivo_dados.read_bytes()
    manifest = {"caches": {"ativo": {"sha256": "a" * 64, "max_period_ref": "202603"}}}
    monkeypatch.setattr(app1.requests, "get", lambda *a, **kw: SimpleNamespace(status_code=200, content=original))
    result, status = app1._carregar_cache_com_freshness(manager, "ativo", manifest)
    assert not result.sucesso and status["stale"] and status["remote_forced"]
    assert cache.arquivo_dados.read_bytes() == original

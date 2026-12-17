from pathlib import Path

import pytest
import requests

from utils.ifdata_cache import publication_diagnostics as publication
from utils.ifdata_cache.manager import CacheManager
from utils.ifdata_cache.release_config import get_release_config


def _asset(name, **overrides):
    return {"name": name, "size": 1024, "state": "uploaded", **overrides}


def _pair(name):
    return [_asset(name + "_dados.parquet"), _asset(name + "_metadata.json")]


def _check(tmp_path, inventory, name="principal"):
    manager = CacheManager(tmp_path)
    return publication.check_publications(manager, get_release_config(), lambda url: inventory)[name]


def test_release_inventory_uses_registered_names_and_dedicated_tags(tmp_path, monkeypatch):
    monkeypatch.setenv("TOMACONTA_COSIF_4010_RELEASE_TAG", "tag-4010")
    monkeypatch.setenv("TOMACONTA_SCR_RELEASE_TAG", "tag-scr")
    manager = CacheManager(tmp_path)
    calls = []
    def load(url):
        calls.append(url)
        if url.endswith("/tag-4010"):
            return {"assets": _pair("cosif_4010")}
        if url.endswith("/tag-scr"):
            return {"assets": []}
        names = ["mercado_credito_sgs", "mercado_imobiliario", "scr_segmento", "balancete_individual",
                 "taxas_juros_historico", "scr_data"]
        extras = ["taxas_juros_historico_manifest.json"] + [
            "taxas_juros_historico_" + path.name
            for path in manager.get_cache("taxas_juros_historico").dimension_paths().values()
        ]
        return {"assets": [a for n in names for a in _pair(n)] + [_asset(f) for f in extras]}

    records = publication.check_publications(manager, get_release_config(), load)
    assert set(records) == set(manager.listar_caches())
    assert len(calls) == 3
    assert records["cosif_4010"]["exists"] and records["cosif_4010"]["tag"] == "tag-4010"
    assert records["taxas_juros_historico"]["exists"]
    assert records["mercado_credito_sgs"]["exists"]
    assert records["balancete_individual"]["exists"]
    assert records["scr_data"]["exists"] is False
    assert records["taxas_juros"]["exists"] is False
    assert records["balancetes"]["exists"] is False


@pytest.mark.parametrize("assets", [
    [_asset("principal_dados.parquet.bak"), _asset("principal_metadata.json")],
    [_asset("principal_cache.pkl")],
    [_asset("principal_dados.parquet", state="starter"), _asset("principal_metadata.json")],
    [_asset("principal_dados.parquet"), _asset("principal_metadata.json", size=0)],
    [_asset("principal_individual_dados.parquet"), _asset("principal_individual_metadata.json")],
])
def test_incomplete_or_similar_assets_do_not_confirm_publication(tmp_path, assets):
    record = _check(tmp_path, {"assets": assets})
    assert record["exists"] is False
    assert record["message"]


def test_confirmed_absence_distinguishes_bundled_runtime_and_remote_only(tmp_path):
    remote = _check(tmp_path, {"assets": []})
    assert publication.cache_status({"exists": True, "origin": "runtime"}, remote) == "Somente local"
    assert publication.cache_status({"exists": True, "origin": "bundled"}, remote) == "Incluído no app"
    assert publication.cache_status({"exists": False}, remote) == "Ausente"
    remote = _check(tmp_path, {"assets": _pair("principal")})
    assert publication.cache_status({"exists": False}, remote) == "Somente na release"


@pytest.mark.parametrize("answer", [requests.Timeout(), requests.HTTPError(), ValueError(), {}, None, {"assets": {}}])
def test_unknown_publication_never_counts_as_local_only(tmp_path, answer):
    def load(url):
        if isinstance(answer, Exception):
            raise answer
        return answer

    records = publication.check_publications(CacheManager(tmp_path), get_release_config(), load)
    for record in records.values():
        assert record["exists"] is None and record["message"]
        for local in ({"exists": True, "origin": "runtime"}, {"exists": False}):
            assert publication.cache_status(local, record) == "Publicação não verificada"


def test_scr_annual_and_spb_dataset_missing_from_inventory(tmp_path):
    manager = CacheManager(tmp_path)
    scr = manager.get_cache("scr_data")
    def load(url):
        if url.endswith("scr_data_metadata.json"):
            return {"anos_materializados": ["2025", "2026"]}
        if url.endswith("spb_meios_pagamento_manifest.json"):
            return {"datasets": {"atm": 2}}
        extras = ["scr_data_ano_2025.parquet", "scr_data_manifest.json", "spb_meios_pagamento_manifest.json"]
        extras += ["scr_data_" + path.name for path in scr.dimension_paths().values()]
        return {"assets": _pair("scr_data") + _pair("spb_meios_pagamento") + [_asset(n) for n in extras]}

    records = publication.check_publications(manager, get_release_config(), load)
    for name, missing in (("scr_data", "2026"), ("spb_meios_pagamento", "atm.parquet")):
        assert records[name]["exists"] is False and missing in records[name]["message"]


def test_admin_screen_preserves_real_gaps_and_distinguishes_network_failure(tmp_path, monkeypatch):
    monkeypatch.setenv("TOMACONTA_LOCAL_MAINTENANCE", "1")
    import app1
    from streamlit.testing.v1 import AppTest

    manager = CacheManager(tmp_path)
    (tmp_path / "data").mkdir(exist_ok=True)
    (tmp_path / "data/bundled").symlink_to(Path(__file__).resolve().parents[1] / "data/bundled",
                                          target_is_directory=True)
    def load(url):
        if url.endswith("/" + manager.get_cache("scr_data").release_tag):
            raise requests.Timeout()
        return {"assets": _pair("cosif_4010") + _pair("principal")}

    monkeypatch.setattr(app1, "CacheManager", lambda: manager)
    monkeypatch.setattr(app1, "_official_read_snapshot", None)
    monkeypatch.setattr(app1, "_carregar_inventario_github", load)
    monkeypatch.setattr(app1, "_senha_admin_configurada", lambda: "fixture")
    monkeypatch.setattr(app1, "_release_config_app", get_release_config)
    monkeypatch.setattr("utils.ifdata_cache.update_app_bridge.bridge_from_env", lambda: None)
    screen = AppTest.from_string("""
import app1
from tabs.atualizar_base import render
render(vars(app1))
""").run(timeout=30)
    assert not screen.exception
    metrics = {m.label: m.value for m in screen.metric}
    assert metrics["Gates verdes"] == "4/4"
    assert metrics["Caches publicados"] == metrics["Somente local"] == "N/D"
    rows = screen.dataframe[0].value.set_index("Cache")
    from utils.ifdata_cache.manager import CACHES_INFO
    assert rows.loc[CACHES_INFO["cosif_4010"]["nome_exibicao"], "Status"] == "Publicado"
    assert rows.loc[CACHES_INFO["taxas_juros"]["nome_exibicao"], "Status"] == "Ausente"
    assert rows.loc[CACHES_INFO["scr_data"]["nome_exibicao"], "GitHub"] == "N/D"
    assert any("Publicação não verificada" in w.value for w in screen.warning)


def test_only_spb_secondary_dataset_changed_after_publication(tmp_path):
    import json
    from utils.ifdata_cache.diagnostics import build_read_diagnostics, sha256_file

    manager = CacheManager(tmp_path)
    cache = manager.get_cache("spb_meios_pagamento")
    (tmp_path / "data").mkdir(exist_ok=True)
    (tmp_path / "data/bundled").symlink_to(Path(__file__).resolve().parents[1] / "data/bundled",
                                          target_is_directory=True)
    local = build_read_diagnostics(manager)["caches"]["spb_meios_pagamento"]
    manifest = json.loads((cache.bundled_dir / cache.manifest_path.name).read_text())
    assets = _pair("spb_meios_pagamento") + [_asset("spb_meios_pagamento_manifest.json")]
    assets[0]["digest"] = "sha256:" + local["sha256"]
    for path in cache.dataset_paths().values():
        if path != cache.arquivo_dados_runtime:
            assets.append(_asset("spb_meios_pagamento_" + path.name,
                                 digest="sha256:" + sha256_file(cache.bundled_dir / path.name)))

    def status():
        def load(url):
            return manifest if url.endswith("spb_meios_pagamento_manifest.json") else {"assets": assets}
        record = publication.check_publications(manager, get_release_config(), load)["spb_meios_pagamento"]
        return publication.cache_status(local, record)

    assert status() == "Publicado"
    next(a for a in assets if a["name"].endswith("_atm.parquet"))["digest"] = "sha256:" + "0" * 64
    assert status() == "Dados diferentes da release"

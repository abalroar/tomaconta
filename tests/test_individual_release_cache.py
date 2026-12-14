from hashlib import sha256
from io import BytesIO
import json
from unittest.mock import Mock

import pandas as pd
import pytest
import requests

from utils.individual_release_cache import ensure_individual_release_cache
from utils.ifdata_cache.base import CacheResult
from utils.ifdata_cache.principal import PrincipalCache, PRINCIPAL_INDIVIDUAL_CONFIG
from utils.ifdata_cache.derived_metrics import DerivedMetricsCache, DERIVED_INDIVIDUAL_CACHE_CONFIG


RELEASE = "https://github.com/abalroar/tomaconta/releases/download/v1.1-cache"


def principal(tmp_path):
    return PrincipalCache(tmp_path, config=PRINCIPAL_INDIVIDUAL_CONFIG, repo_prefix="principal_individual")


def derived(tmp_path):
    return DerivedMetricsCache(tmp_path, config=DERIVED_INDIVIDUAL_CACHE_CONFIG)


@pytest.fixture(params=[principal, derived], ids=["principal", "derived"])
def cache(request, tmp_path):
    return request.param(tmp_path)


def frame_for(cache, value=1.0):
    common = {"Instituição": ["BANCO A S.A."], "Período": ["2/2026"]}
    if cache.config.nome == "principal_individual":
        return pd.DataFrame({**common, "Ativo Total": [value]})
    return pd.DataFrame({**common, "Métrica": ["Desp Captação / Captação"], "Valor": [value], "Unidade": ["%"]})


def released_bytes(frame):
    buffer = BytesIO()
    frame.to_parquet(buffer, index=False, compression="gzip")
    return buffer.getvalue()


def manifest(cache, raw, **extra):
    return {"cache": cache.config.nome, "exists": True, "sha256": sha256(raw).hexdigest(),
            "record_count": 1, "max_period": "2/2026", **extra}


def seed(cache, value=1.0):
    assert cache.salvar_local(frame_for(cache, value), fonte="old_local").sucesso
    return cache.arquivo_dados_runtime.read_bytes(), cache.arquivo_metadata_runtime.read_bytes()


def mocked_download(monkeypatch, raw):
    response = Mock(content=raw)
    response.raise_for_status.return_value = None
    get = Mock(return_value=response)
    monkeypatch.setattr("utils.individual_release_cache.requests.get", get)
    return get


def assert_unchanged(cache, original):
    assert cache.arquivo_dados_runtime.read_bytes() == original[0]
    assert cache.arquivo_metadata_runtime.read_bytes() == original[1]


def test_same_cardinality_and_period_with_new_hash_forces_published_revision(cache, monkeypatch):
    old_bytes, _ = seed(cache, 1.0)
    new = released_bytes(frame_for(cache, 2.0))
    assert sha256(old_bytes).digest() != sha256(new).digest()
    get = mocked_download(monkeypatch, new)
    path = ensure_individual_release_cache(cache, manifest(cache, new), RELEASE)
    assert path == cache.read_data_file
    assert path.read_bytes() == new
    value_column = "Ativo Total" if cache.config.nome == "principal_individual" else "Valor"
    assert pd.read_parquet(path)[value_column].tolist() == [2.0]
    get.assert_called_once()
    url = get.call_args.args[0]
    assert f"/{cache.config.nome}_dados.parquet?" in url
    assert sha256(new).hexdigest() in url
    assert get.call_args.kwargs["timeout"] == 120
    metadata = json.loads(cache.arquivo_metadata_runtime.read_text())
    assert metadata["extra"]["release_asset_sha256"] == sha256(new).hexdigest()


def test_identical_hash_uses_existing_source_without_network(cache, monkeypatch):
    original = seed(cache)
    get = mocked_download(monkeypatch, b"must not be downloaded")
    assert ensure_individual_release_cache(cache, manifest(cache, original[0]), RELEASE) == cache.read_data_file
    get.assert_not_called()
    assert_unchanged(cache, original)


def test_wrong_download_hash_never_overwrites_current_cache(cache, monkeypatch):
    original = seed(cache)
    expected = released_bytes(frame_for(cache, 2.0))
    mocked_download(monkeypatch, b"different source")
    with pytest.raises(ValueError, match="SHA-256"):
        ensure_individual_release_cache(cache, manifest(cache, expected), RELEASE)
    assert_unchanged(cache, original)


def test_http_failure_does_not_serve_or_replace_old_source(cache, monkeypatch):
    original = seed(cache)
    get = Mock(side_effect=requests.RequestException("source unavailable"))
    monkeypatch.setattr("utils.individual_release_cache.requests.get", get)
    with pytest.raises(requests.RequestException):
        ensure_individual_release_cache(cache, manifest(cache, released_bytes(frame_for(cache, 2.0))), RELEASE)
    assert_unchanged(cache, original)


@pytest.mark.parametrize("problem", ["invalid_parquet", "invalid_schema", "wrong_size", "wrong_record_count"])
def test_matching_hash_still_requires_valid_source_and_manifest_contract(cache, monkeypatch, problem):
    original = seed(cache)
    raw = b"not parquet" if problem == "invalid_parquet" else released_bytes(
        pd.DataFrame({"unrelated": [1]}) if problem == "invalid_schema" else frame_for(cache, 2.0))
    info = manifest(cache, raw)
    if problem == "wrong_size":
        info["size_bytes"] = len(raw) + 1
    elif problem == "wrong_record_count":
        info["record_count"] = 2
    mocked_download(monkeypatch, raw)
    with pytest.raises(ValueError):
        ensure_individual_release_cache(cache, info, RELEASE)
    assert_unchanged(cache, original)


def test_failed_save_in_staging_does_not_replace_old_data_or_metadata(cache, monkeypatch):
    original = seed(cache)
    raw = released_bytes(frame_for(cache, 2.0))
    mocked_download(monkeypatch, raw)

    def failed_save(staged, *args, **kwargs):
        staged.arquivo_dados_runtime.write_bytes(b"partial serializer output")
        return CacheResult(False, "save failed", fonte="nenhum")

    monkeypatch.setattr(type(cache), "salvar_local", failed_save)
    with pytest.raises(ValueError, match="save failed"):
        ensure_individual_release_cache(cache, manifest(cache, raw), RELEASE)
    assert_unchanged(cache, original)


def test_original_asset_bytes_are_preserved_after_metadata_serialization(cache, monkeypatch):
    frame = frame_for(cache, 2.0)
    raw = released_bytes(frame)
    seed(cache)
    # Gzip and the serializer's default compression encode identical rows differently.
    serialized = BytesIO()
    frame.to_parquet(serialized, index=False)
    assert serialized.getvalue() != raw
    get = mocked_download(monkeypatch, raw)
    info = {"cache": cache.config.nome, "files": {"parquet": {
        "asset_name": f"{cache.config.nome}_dados.parquet", "sha256": sha256(raw).hexdigest(), "size_bytes": len(raw)}}}
    assert ensure_individual_release_cache(cache, info, RELEASE).read_bytes() == raw
    assert ensure_individual_release_cache(cache, info, RELEASE).read_bytes() == raw
    assert get.call_count == 1
    loaded = cache.carregar_local()
    assert loaded.sucesso, loaded.mensagem
    integrity = json.loads(cache.arquivo_metadata_runtime.read_text())["integridade"]
    assert integrity["sha256"] == sha256(raw).hexdigest()
    assert integrity["tamanho_bytes"] == len(raw)


@pytest.mark.parametrize("manifest_publication_id", [None, "release-new"])
def test_verified_release_replaces_protected_old_bundle(cache, monkeypatch, manifest_publication_id):
    old_frame = frame_for(cache, 1.0)
    cache.bundled_dir.mkdir(parents=True, exist_ok=True)
    old_frame.to_parquet(cache.bundled_dir / cache.config.arquivo_dados, index=False)
    (cache.bundled_dir / cache.config.arquivo_metadata).write_text(json.dumps({
        "publication_id": "bundled-old", "periodos": ["2/2026"],
        "total_registros": 1, "colunas": list(old_frame.columns), "formato": "parquet",
    }))
    seed(cache, 0.5)
    assert cache.read_data_file.parent == cache.bundled_dir
    raw = released_bytes(frame_for(cache, 2.0))
    get = mocked_download(monkeypatch, raw)
    info = manifest(cache, raw, publication_id=manifest_publication_id)

    activated = ensure_individual_release_cache(cache, info, RELEASE)

    assert activated == cache.arquivo_dados_runtime
    assert activated.read_bytes() == raw
    metadata = json.loads(cache.arquivo_metadata_runtime.read_text())
    assert metadata.get("publication_id") == manifest_publication_id
    assert metadata["baseline_publication_id"] == "bundled-old"
    assert metadata["integridade"]["sha256"] == sha256(raw).hexdigest()
    assert metadata["extra"]["release_asset_sha256"] == sha256(raw).hexdigest()
    loaded = cache.carregar_local()
    assert loaded.sucesso, loaded.mensagem
    value_column = "Ativo Total" if cache.config.nome == "principal_individual" else "Valor"
    assert loaded.dados[value_column].tolist() == [2.0]
    assert ensure_individual_release_cache(cache, info, RELEASE) == activated
    get.assert_called_once()


def test_verified_release_missing_bundled_period_never_promotes(cache, monkeypatch):
    original = seed(cache)
    cache.bundled_dir.mkdir(parents=True, exist_ok=True)
    older_frame = frame_for(cache)
    older_frame["Período"] = "1/2026"
    older_frame.to_parquet(cache.bundled_dir / cache.config.arquivo_dados, index=False)
    (cache.bundled_dir / cache.config.arquivo_metadata).write_text(json.dumps({
        "publication_id": "bundled-old", "periodos": ["1/2026", "2/2026"],
    }))
    raw = released_bytes(frame_for(cache, 2.0))
    mocked_download(monkeypatch, raw)
    with pytest.raises(ValueError, match="não cobre os períodos"):
        ensure_individual_release_cache(cache, manifest(cache, raw), RELEASE)
    assert_unchanged(cache, original)


def test_missing_hash_or_wrong_cache_identity_blocks_before_network(cache, monkeypatch):
    original = seed(cache)
    get = mocked_download(monkeypatch, b"unverified")
    with pytest.raises(ValueError, match="SHA-256"):
        ensure_individual_release_cache(cache, {"cache": cache.config.nome}, RELEASE)
    with pytest.raises(ValueError, match="não corresponde"):
        ensure_individual_release_cache(cache, {"cache": "principal", "sha256": sha256(original[0]).hexdigest()}, RELEASE)
    get.assert_not_called()
    assert_unchanged(cache, original)


@pytest.fixture
def revisao_individual(cache):
    anterior = released_bytes(frame_for(cache, 1.0))
    revisao = released_bytes(frame_for(cache, 2.0))
    cache.bundled_dir.mkdir(parents=True, exist_ok=True)
    arquivo = cache.bundled_dir / cache.config.arquivo_dados
    arquivo.write_bytes(revisao)
    (cache.bundled_dir / cache.config.arquivo_metadata).write_text(json.dumps({
        "publication_id": "auditoria", "periodos": ["2/2026"],
        "supersedes_sha256": sha256(anterior).hexdigest(),
        "sha256": sha256(revisao).hexdigest(),
    }))
    return anterior, arquivo


def test_revisao_embutida_substitui_so_a_assinatura_anterior(cache, revisao_individual, monkeypatch):
    anterior, arquivo = revisao_individual
    revisao = arquivo.read_bytes()
    futura = released_bytes(frame_for(cache, 3.0))
    get = mocked_download(monkeypatch, anterior)
    assert ensure_individual_release_cache(cache, manifest(cache, anterior), RELEASE) == arquivo
    get.assert_not_called()

    arquivo.write_bytes(b"corrompido")
    with pytest.raises(ValueError, match="SHA-256"):
        ensure_individual_release_cache(cache, manifest(cache, anterior), RELEASE)
    get.assert_not_called()

    arquivo.write_bytes(revisao)
    get = mocked_download(monkeypatch, futura)
    assert ensure_individual_release_cache(cache, manifest(cache, futura), RELEASE).read_bytes() == futura
    get.assert_called_once()
    # Um manifesto antigo não pode desfazer a revisão seguinte já verificada.
    assert ensure_individual_release_cache(cache, manifest(cache, anterior), RELEASE).read_bytes() == futura
    get.assert_called_once()


@pytest.mark.parametrize("origem", ["copia", "recalculo"])
def test_manifesto_substituido_preserva_runtime_atual(cache, revisao_individual, monkeypatch, origem):
    anterior, arquivo = revisao_individual
    if origem == "copia":
        assert cache.salvar_arquivo_local(arquivo, cache._publication_metadata()).sucesso
    else:
        fonte = "ifdata_web" if cache.config.nome == "principal_individual" else "derivado"
        assert cache.salvar_local(frame_for(cache, 2.5), fonte=fonte).sucesso
    assert cache.read_data_file == cache.arquivo_dados_runtime
    original = cache.arquivo_dados_runtime.read_bytes(), cache.arquivo_metadata_runtime.read_bytes()
    get = mocked_download(monkeypatch, anterior)
    assert ensure_individual_release_cache(cache, manifest(cache, anterior), RELEASE) == cache.arquivo_dados_runtime
    get.assert_not_called()
    assert_unchanged(cache, original)


def test_runtime_substituido_com_baseline_atual_perde_precedencia(cache, revisao_individual, monkeypatch):
    anterior, arquivo = revisao_individual
    antigo = arquivo.parent / "anterior.parquet"
    antigo.write_bytes(anterior)
    assert cache.salvar_arquivo_local(antigo, {
        "publication_id": "anterior", "baseline_publication_id": "auditoria",
        "periodos": ["2/2026"], "sha256": sha256(anterior).hexdigest(),
    }).sucesso
    get = mocked_download(monkeypatch, anterior)
    assert cache.read_data_file == arquivo
    assert cache._read_paths({p.name: p for p in cache._runtime_paths()})[:2] == (
        arquivo, arquivo.parent / cache.config.arquivo_metadata,
    )
    for raw in (anterior, arquivo.read_bytes()):
        assert ensure_individual_release_cache(cache, manifest(cache, raw), RELEASE) == arquivo
        pd.testing.assert_frame_equal(cache.carregar_local().dados, frame_for(cache, 2.0))
    get.assert_not_called()


@pytest.mark.parametrize("name", ["dre_individual", "principal_individual"])
@pytest.mark.parametrize("changed", [True, False])
@pytest.mark.parametrize("nested", [True, False])
def test_freshness_checks_same_period_sha(tmp_path, monkeypatch, name, changed, nested):
    import app1
    from utils.ifdata_cache.manager import CacheManager

    manager = CacheManager(tmp_path)
    cache = manager.get_cache(name)
    frame = pd.DataFrame({"Instituição": ["BANCO A S.A."] * 2, "Período": ["1/2026", "2/2026"],
                          "Lucro Líquido": [80, 100]})
    assert cache.salvar_local(frame).sucesso
    raw = cache.read_data_file.read_bytes()
    if changed:
        frame.loc[1, "Lucro Líquido"] = 125
        raw = released_bytes(frame)
    get = mocked_download(monkeypatch, raw)
    if not changed:
        get.side_effect = AssertionError("download desnecessário")
    info = manifest(cache, raw, record_count=2, period_count=2)
    if nested:
        info["files"] = {"parquet": {"sha256": info.pop("sha256")}}
    bundle = {"release": {"release_base_url": RELEASE}, "caches": {name: info}}

    result, status = app1._carregar_cache_com_freshness(manager, name, bundle)

    assert result.sucesso and not status["stale"]
    assert result.dados["Lucro Líquido"].iloc[-1] == (125 if changed else 100)
    assert cache.read_data_file.read_bytes() == raw
    assert status["remote_forced"] is changed
    assert status["fallback_release_base"] == (RELEASE if changed else "")
    assert get.call_count == int(changed)


@pytest.mark.parametrize("nested", [True, False])
def test_dre_tokens_follow_both_sha_even_with_same_timestamp(monkeypatch, nested):
    import app1
    from tabs import dre_individual

    tokens = []
    manifest_data = {"caches": {name: {"sha256": "1" * 64, "max_period": "2/2026"}
                               for name in ("principal_individual", "dre_individual")}}

    if nested:
        for item in manifest_data["caches"].values():
            item["files"] = {"parquet": {"sha256": item.pop("sha256")}}

    def decorate(func):
        def capture(token):
            tokens.append((func.__name__, token))
            return None, None, {}
        return capture

    api = dict(vars(app1), _carregar_manifest_bundled_cache=lambda *_: {},
               _carregar_manifest_release_cache=lambda *_: manifest_data,
               revision_cache_data=lambda **_: decorate)
    monkeypatch.setattr(dre_individual, "st", Mock())
    for name in (None, "principal_individual", "dre_individual"):
        if name:
            item = manifest_data["caches"][name]
            descriptor = item["files"]["parquet"] if nested else item
            descriptor["sha256"] = "2" * 64
        with pytest.raises(StopIteration):
            dre_individual.st.stop.side_effect = StopIteration
            dre_individual.render(api)
    for loader in ("load_dre_individual_data", "load_principal_individual_data"):
        assert len({token for fn, token in tokens if fn == loader}) == 3


@pytest.mark.parametrize("name", ["bloprudencial", "balancete_individual"])
@pytest.mark.parametrize("case", ["revision", "same", "older", "hotfix", "invalid", "wrong_period"])
def test_cosif_same_period_revisions(tmp_path, monkeypatch, name, case):
    from unittest.mock import MagicMock
    from utils.ifdata_cache.manager import CacheManager
    from utils.individual_release_cache import ensure_published_bloprudencial, ensure_published_individual_statements

    cache = CacheManager(tmp_path).get_cache(name)
    ensure = (ensure_published_bloprudencial if name == "bloprudencial"
              else ensure_published_individual_statements)
    frame = pd.DataFrame({"DATA_BASE": ["202609"], "Período": ["202609"], "SALDO": [500.]})
    revised = frame.assign(SALDO=520.)
    if case == "wrong_period":
        revised = revised.assign(DATA_BASE="202606", Período="202606")
    raw = released_bytes(revised)
    if case in {"hotfix", "revision"}:
        cache.bundled_dir.mkdir(parents=True)
        hotfix = released_bytes(frame)
        (cache.bundled_dir / "dados.parquet").write_bytes(hotfix)
        (cache.bundled_dir / "metadata.json").write_text(json.dumps({
            "periodos": ["202609"], "publication_id": "correcao", "sha256": sha256(hotfix).hexdigest(),
            "supersedes_sha256": sha256(raw).hexdigest() if case == "hotfix" else None}))
    else:
        assert cache.salvar_local(frame).sucesso
    original = cache.read_data_file.read_bytes()
    if case == "same":
        raw = original
    info = manifest(cache, raw, max_period_ref="202606" if case == "older" else "202609")
    if case == "invalid":
        info["sha256"] = "sem hash"
    meta = {"periodos": ["202609"], "baseline_publication_id": "outra-publicacao",
            "cosif_decisions": [{"account": "123", "row": "provision"}]}

    def response(url, **kwargs):
        result = MagicMock(content=raw)
        result.json.return_value = meta
        result.__enter__.return_value = result
        result.iter_content.return_value = [json.dumps(meta).encode() if "metadata" in url else raw]
        return result

    get = Mock(side_effect=response)
    monkeypatch.setattr(requests, "get", get)
    if case in {"invalid", "wrong_period"}:
        with pytest.raises(ValueError, match="SHA-256" if case == "invalid" else "competência"):
            ensure(cache, info, RELEASE)
    else:
        assert ensure(cache, info, RELEASE) is (case == "revision")
    if case in {"revision", "wrong_period"}:
        assert get.call_count == 2
        assert all(info["sha256"] in call.args[0] for call in get.call_args_list)
    else:
        get.assert_not_called()
    if case == "revision":
        assert cache.read_data_file.read_bytes() == raw
        assert pd.read_parquet(cache.read_data_file).SALDO.item() == 520.
        if name == "bloprudencial":
            assert cache.row_overrides() == {"123": "provision"}
    else:
        assert cache.read_data_file.read_bytes() == original


def test_individual_older_manifest_cannot_downgrade_runtime(tmp_path, monkeypatch):
    cache = principal(tmp_path)
    old = seed(cache)
    raw = released_bytes(frame_for(cache).assign(Período="1/2026"))
    get = mocked_download(monkeypatch, raw)
    with pytest.raises(ValueError, match="competência"):
        ensure_individual_release_cache(cache, manifest(cache, raw, max_period="1/2026"), RELEASE)
    get.assert_not_called()
    assert_unchanged(cache, old)


@pytest.mark.parametrize("name", ["dre_individual", "principal_individual", "ativo"])
def test_failed_reissue_cannot_fall_back_to_previous_digest(tmp_path, monkeypatch, name):
    import app1
    from utils.ifdata_cache.manager import CacheManager

    manager = CacheManager(tmp_path)
    cache = manager.get_cache(name)
    frame = pd.DataFrame({"Instituição": ["BANCO A S.A."], "Período": ["2/2026"], "Lucro Líquido": [100]})
    assert cache.salvar_local(frame).sucesso
    original = cache.arquivo_dados.read_bytes()
    revised = released_bytes(frame.assign(**{"Lucro Líquido": [125]}))
    manifests = [{"release": {"release_base_url": RELEASE}, "caches": {name: manifest(cache, raw)}}
                 for raw in (revised, original)]
    get = mocked_download(monkeypatch, original)
    get.return_value.status_code = 200
    result, status = app1._carregar_cache_com_freshness(manager, name, manifests)
    assert not result.sucesso and status["remote_forced"]
    assert cache.arquivo_dados.read_bytes() == original
    get.assert_called_once()

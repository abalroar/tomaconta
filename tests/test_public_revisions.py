"""Recuperação, comprovantes e comparação da prévia com os registros publicados."""
from types import SimpleNamespace
from unittest.mock import Mock

from openpyxl import load_workbook
import pandas as pd
import pytest
import requests

from tests.test_public_base import job, report, SHA, HASH, CONTENT
from tools import public_base as worker
from utils.ifdata_cache import public_reader as reader, public_revisions as audit, public_data as data
from utils.ifdata_cache.public_actions import PublicError
from utils.ifdata_cache.public_impact import row_delta, payment_delta
from tabs import public_update as ui


@pytest.mark.parametrize("fault", ["none", "changed", "wrong_group", "wrong_parent", "file", "race", "no_parent"])
def test_restoration_only_to_verified_direct_parent(monkeypatch, tmp_path, fault):
    current, parent = report(), report(sequence=1, version="tc-base-33-1", previous=None)
    head = Mock(side_effect=[("main-data", current), ("other" if fault == "race" else "main-data", current)])
    monkeypatch.setattr(worker, "head", head)
    activate = Mock()
    monkeypatch.setattr(worker, "activate", activate)
    if fault == "wrong_parent":
        parent["version"] = "tc-base-2-1"
    if fault == "no_parent":
        current["previous"] = None
    def get(path):
        if path == "/git/commits/main-data":
            return {"parents": [{"sha": "previous-data"}]}
        if path == "/git/ref/heads/main":
            return {"object": {"sha": SHA}}
        raise AssertionError(path)
    def content(client, ref):
        assert ref == "previous-data"
        return parent
    client = SimpleNamespace(get=get)
    monkeypatch.setattr(worker, "at_commit", content)
    monkeypatch.setattr(worker, "download_package", Mock())
    monkeypatch.setattr(data, "unpack", Mock())
    monkeypatch.setattr(data, "validate_read", Mock(side_effect=PublicError("corrompido") if fault == "file" else None))
    args = dict(approval=data.restore_code(current) if fault != "changed" else "outra",
                group="financeiro" if fault != "wrong_group" else "porte", folder=tmp_path, commit=SHA)
    if fault != "none":
        with pytest.raises(PublicError):
            worker.restore(client, **args)
        activate.assert_not_called()
        return
    result = worker.restore(client, **args)
    assert result["status"] == "restored" and result["sequence"] == 3
    assert result["version"] == "tc-base-33-1" and result["previous"] == current["version"]
    assert activate.call_args.args[2] == "main-data" and activate.call_count == 1
    data.validate_read.assert_called_once()
    assert data.restore_code(result) in worker.summary(result, 58, 1)


def test_restoration_does_not_reopen_previously_approved_draft(monkeypatch, tmp_path):
    from tests.test_public_base import Fake
    gh = Fake()
    monkeypatch.setattr(worker, "head", lambda gh: ("new", report(sequence=4)))
    with pytest.raises(PublicError):
        worker.publish(gh, approval=worker.confirmation(job(), report()), group="financeiro", commit=SHA, folder=tmp_path)
    assert not gh.uploaded


def test_release_retries_only_public_read(monkeypatch, tmp_path):
    path = tmp_path / "data.zip"
    path.write_bytes(CONTENT)
    asset = {"name": data.FILE, "size": path.stat().st_size, "digest": "sha256:" + HASH}
    response = SimpleNamespace(status_code=200, json=lambda: dict(draft=False, id=8, assets=[asset]))
    client = SimpleNamespace(request=Mock(return_value=response))
    download = Mock(side_effect=[requests.HTTPError(), requests.Timeout(), None])
    monkeypatch.setattr(worker, "download_package", download)
    monkeypatch.setattr(worker.time, "sleep", lambda n: None)
    worker.release(client, report(), path, tmp_path / "check")
    assert download.call_count == 3 and client.request.call_count == 1
    assert client.request.call_args.args[0] == "GET"


def test_cold_start_bad_local_and_remote_data_warns(monkeypatch, tmp_path):
    monkeypatch.setattr(reader, "MIRROR", tmp_path)
    (tmp_path / "active.json").write_text("{")
    reader.sync_public.clear()
    snapshot, warning = reader.sync_public()
    assert snapshot is None and "referência" in warning
    reader.sync_public.clear()


def test_previous_verified_version_survives_network_failure(monkeypatch):
    active = object()
    monkeypatch.setattr(reader, "LocalRevisionStore", lambda path: SimpleNamespace(current=lambda: active))
    monkeypatch.setattr(reader, "read_pointer", Mock(side_effect=requests.Timeout("endereço protegido")))
    reader.sync_public.clear()
    snapshot, warning = reader.sync_public()
    assert snapshot is active and "última versão" in warning and "protegido" not in warning
    reader.sync_public.clear()


def test_excel_pairs_by_key_distinguishes_missing_from_zero_and_never_evaluates_sources(tmp_path):
    before, after = tmp_path / "old", tmp_path / "new"
    pd.DataFrame({"data": ["2025-01", "2025-01"], "serie": ["=1+1","b"], "valor": [0., -4.]}).to_parquet(before)
    pd.DataFrame({"data": ["2025-02", "2025-01", "2025-01"], "serie": ["z","c","=1+1"],
                  "valor": [555., 34., None]}).to_parquet(after)
    revisions = audit.Revisions()
    result = row_delta("mercado_credito_sgs", before, after, revisions=revisions)
    assert result["added"] == 2 and result["removed"] == 1 and result["modified"] == 1
    path = tmp_path / "revisoes.xlsx"
    index = revisions.save(path, "tc-base-1-1")
    assert index["sha256"] == data.digest(path) and index["partial"] == []
    with path.open("rb") as file:
        book = load_workbook(file)
        sheet = book.active
        records = list(sheet.values)[2:]
        assert [r[4] for r in records] == [-4, 0, "N/D", 34]
        assert not any(c.data_type == "f" for row in sheet for c in row)
        assert records[1][3] == "=1+1" and records[1][1] == "Anterior" and records[2][1] == "Prévia"
        book.close()


def test_payment_excel_handles_repeated_rows_and_omits_new_months(tmp_path):
    old, new = tmp_path / "a", tmp_path / "b"
    pd.DataFrame({"ano_mes": ["202601", "202601"], "valor": [3, 3]}).to_parquet(old)
    pd.DataFrame({"ano_mes": ["202601", "202601", "202602"], "valor": [4, 3, 7]}).to_parquet(new)
    revisions = audit.Revisions()
    delta = payment_delta(old, new, name="nucleo_mensal", revisions=revisions)
    assert delta == {"new_periods": ["202602"], "revisions": ["202601"]}
    rows = revisions.sheets["nucleo_mensal"][1]
    assert [row[-1] for row in rows] == [3, 4]


def test_tampered_excel_is_not_offered_to_analyst():
    client = SimpleNamespace(artifact=lambda *args: b"outra planilha")
    ui._review_bytes.clear()
    with pytest.raises(PublicError):
        ui._review_bytes(client, job(), HASH)
    ui._review_bytes.clear()


def test_action_summary_has_confirmation_only_if_ready():
    for status in ("ready", "unchanged", "review", "blocked"):
        text = worker.summary(report(status=status, excluded={"2026-09": ["S1"]}), 52, 1)
        assert ("52-1-" + HASH in text) == (status == "ready")
        assert "2026-09" in text


def test_worker_refuses_dispatch_outside_main(monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", data.REPO)
    monkeypatch.setenv("GITHUB_REF", "refs/heads/other")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    with pytest.raises(SystemExit):
        worker.main()


def test_compensating_uf_corrections_show_up_even_when_region_is_unchanged(tmp_path):
    from utils.ifdata_cache.public_impact import add_impact, preserve
    annual = tmp_path / "2026.parquet"
    regional = tmp_path / "dados.parquet"
    info = {"data_base": ["2026-06"] * 2, "uf": ["SP", "RJ"], "segmento": ["S1"] * 2,
            "cliente": ["PJ"] * 2, "porte": ["G"] * 2, "modalidade": ["A"] * 2,
            "submodalidade": ["B"] * 2, "modalidade_bcb": ["C"] * 2, "carteira_ativa": [100, 120]}
    frame = pd.DataFrame(info)
    frame.to_parquet(annual)
    frame.iloc[:1].drop(columns=["uf", "segmento"]).assign(regiao="SE", carteira_ativa=220).to_parquet(regional)
    cache = SimpleNamespace(anos_locais=lambda: [2026], annual_path=lambda year: annual, arquivo_dados=regional)
    manager = SimpleNamespace(get_cache=lambda key: cache)
    folder = tmp_path / "antes"
    preserve(manager, "scr", folder)
    frame.assign(carteira_ativa=[101, 119]).to_parquet(annual)
    revisions = audit.Revisions()
    report = add_impact(manager, "scr", folder, [{"source": "scr_data"}], revisions=revisions)[0]
    assert not report["modified"] and report["years"]["2026"]["modified"] == 2
    assert "scr_uf_2026" in revisions.sheets
    cache.anos_locais = lambda: []
    with pytest.raises(PublicError):
        add_impact(manager, "scr", folder, [{"source": "scr_data"}])


def test_first_month_of_a_new_year_is_an_inclusion(tmp_path):
    after = tmp_path / "dados.parquet"
    pd.DataFrame({"data": ["2026-01"], "serie": ["a"], "valor": [36]}).to_parquet(after)
    result = row_delta("mercado_credito_sgs", None, after, revisions=audit.Revisions())
    assert result["added"] == 1 and not result["revisions"]


def test_public_rates_ignore_local_supplement_and_refuse_write(tmp_path):
    from utils.ifdata_cache import taxas_juros_historico as rates
    from utils.ifdata_cache.official_store import OfficialReadOnlyError
    active = SimpleNamespace(manifest={"metadata": {"public": report()}}, root=tmp_path)
    manager = SimpleNamespace(_official_snapshot=active)
    assert rates._recentes_dir(manager).parent == tmp_path
    with pytest.raises(OfficialReadOnlyError):
        rates.atualizar_taxas_juros_recentes(manager)


def test_dual_calendar_checks_include_both_month_and_previous_quarter(monkeypatch, tmp_path):
    from tools import prepare_public_base as prep
    monkeypatch.setattr(prep, "discover_source", lambda root: ("202610", tmp_path / "arquivo.csv"))
    raw = {"status": "unchanged", "validation": {"review": [], "checks": 15, "institutions": 8,
            "warnings": [{"check": "Diferença"}]}, "ifdata_period": "202609",
           "ifdata_validation": {"checks": 127, "warnings": [{"check": "Diferença"}]}}
    monkeypatch.setattr(prep, "update", lambda *args, **kwargs: (raw, None))
    output = prep.financial(tmp_path, {"bloprudencial": {"max_period_ref": "202610"}})
    assert output[0]["checks"] == 142 and output[0]["warning_types"] == {"Diferença": 2}


def test_monthly_comparison_rejects_an_individual_balance_with_different_amount(tmp_path, monkeypatch):
    from tools import prepare_public_base as prep
    from utils.ifdata_cache import update_service
    from utils.ifdata_cache.balancete_individual import COLUMNS
    df = pd.DataFrame([dict.fromkeys(COLUMNS, "a")]).assign(DATA_BASE="202609", CONTA="1100000001", SALDO=-100.)
    path = tmp_path / "4010.parquet"
    df.to_parquet(path, index=False)
    raw = SimpleNamespace(arquivo_dados=path)
    closing = SimpleNamespace(load_period=lambda q: df.assign(SALDO=100.))
    caches = {"cosif_4010": raw, "balancete_individual": closing}
    monkeypatch.setattr(prep, "CacheManager", lambda directory: SimpleNamespace(get_cache=caches.get))
    monkeypatch.setattr(update_service, "run_adapter_update", lambda *args, **kwargs: None)
    before = {"cosif_4010": {"max_period_ref": "202609"}}
    calendar = [{"month": "202609", "quarter": "202609"}]
    with pytest.raises(PublicError, match="divergem"):
        prep.monthly_individual(tmp_path, before, calendar)
    closing.load_period = lambda q: df
    prep.monthly_individual(tmp_path, before, calendar)

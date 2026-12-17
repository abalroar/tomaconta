"""Contratos de consulta, publicação e leitura. Nenhuma chamada ao GitHub real."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

import pandas as pd
import pytest
import requests
import yaml

from tools import public_base as worker
from tools.prepare_public_base import other_source
from utils.ifdata_cache import public_data as data
from utils.ifdata_cache import public_reader as reader
from utils.ifdata_cache.public_actions import GitHub, PublicError, PATH, confirmation
from utils.ifdata_cache.public_impact import row_delta, payment_delta
from utils.ifdata_cache.official_store import (
    LocalRevisionStore, begin_official_read, get_official_read_snapshot, writable_cache_context,
)

NOW = datetime(2026, 12, 16, 15, 10, tzinfo=timezone.utc)
SHA = "a" * 40
CONTENT = b"somente o conteudo aprovado"
HASH = hashlib.sha256(CONTENT).hexdigest()


def job(number=52, **options):
    return dict({"id": number, "head_branch": "main", "head_sha": SHA, "event": "workflow_dispatch",
                 "head_repository": {"full_name": data.REPO}, "repository": {"full_name": data.REPO},
                 "run_attempt": 1, "path": PATH, "conclusion": "success", "status": "completed",
                 "created_at": NOW.isoformat(), "display_title": "consultar · financeiro"}, **options)


def report(**options):
    return dict({"schema": 1, "group": "financeiro", "status": "ready", "created": NOW.isoformat(),
                 "version": "tc-base-52-1", "commit": SHA, "parent": "b" * 40, "size": len(CONTENT),
                 "sequence": 2, "previous": "tc-base-33-1", "sha256": HASH,
                 "changes": [{"source": "principal", "before": "202606", "after": "202609",
                              "rows_before": 123, "rows_after": 127, "added": 4, "modified": 0, "removed": 0}]},
                **options)


def test_workflow_limits_credentials_and_does_not_run_code_from_inputs():
    path = Path(__file__).resolve().parents[1] / PATH
    body = path.read_text()
    workflow = yaml.load(body, Loader=yaml.BaseLoader)
    assert set(workflow["on"]) == {"workflow_dispatch"}
    assert set(workflow["on"]["workflow_dispatch"]["inputs"]["base"]["options"]) == set(data.GROUPS)
    assert workflow["permissions"] == {}
    assert workflow["jobs"]["consultar"]["permissions"] == {"contents": "read"}
    assert workflow["jobs"]["publicar"]["permissions"] == {"contents": "write", "actions": "read"}
    for key, section in workflow["jobs"].items():
        assert data.REPO in section["if"] and "refs/heads/main" in section["if"]
        assert section["concurrency"]["cancel-in-progress"] == "false"
        for step in section["steps"]:
            if "uses" in step:
                assert len(step["uses"].split("@")[-1]) == 40
            assert "inputs." not in step.get("run", "")
            if "TC_TOKEN" in step.get("env", {}):
                assert step["run"] == "python -m tools.public_base"
    assert "persist-credentials: true" not in body


def test_dispatch_uses_only_fixed_repository_and_separate_steps(monkeypatch):
    calls = []
    def send(method, url, **kwargs):
        calls.append((method, url, kwargs))
        return SimpleNamespace(status_code=200, json=lambda: {"workflow_run_id": 52})
    monkeypatch.setattr(requests, "request", send)
    cli = GitHub("servidor")
    assert cli.dispatch("financeiro") == 52
    cli.dispatch("financeiro", confirmation(job(), report()))
    assert [c[2]["json"]["inputs"]["operacao"] for c in calls] == ["consultar", "publicar"]
    for method, url, args in calls:
        assert method == "POST" and url.endswith("/actions/workflows/atualizar-base.yml/dispatches")
        assert args["json"]["ref"] == "main" and "servidor" not in str(args["json"])
        assert not args["allow_redirects"]
    for group, token in [("desconhecido", ""), ("financeiro", "qualquer resumo")]:
        with pytest.raises(PublicError):
            cli.dispatch(group, token)
    assert len(calls) == 2


@pytest.mark.parametrize("changes", [{"head_branch": "outra"}, {"event": "pull_request"}, {"path": "outro.yml"},
                                     {"head_sha": "c" * 40}, {"run_attempt": 2}, {"conclusion": "failure"},
                                     {"head_repository": {"full_name": "outra/origem"}}])
def test_receipt_is_bound_to_source_and_attempt(changes):
    with pytest.raises(PublicError):
        confirmation(job(**changes), report())


@pytest.mark.parametrize("status", ["review", "unchanged", "blocked", "published"])
def test_only_ready_previews_can_be_released(status):
    with pytest.raises(PublicError):
        confirmation(job(), report(status=status))


def test_artifact_validates_digest_and_does_not_forward_credential(monkeypatch):
    contents = io.BytesIO()
    with ZipFile(contents, "w") as f:
        f.writestr("previa.json", json.dumps(report()))
    raw = contents.getvalue()
    meta = {"name": "previa-1", "expired": False, "size_in_bytes": len(raw), "id": 94,
            "digest": "sha256:" + hashlib.sha256(raw).hexdigest()}
    cli = GitHub("segredo-ficticio")
    monkeypatch.setattr(cli, "get", lambda path: {"artifacts": [meta]})
    monkeypatch.setattr(cli, "request", lambda *a, **kw: SimpleNamespace(headers={"Location": "https://storage.example/package"}))
    def fetch(url, **kwargs):
        assert "headers" not in kwargs
        response = requests.Response()
        response.status_code = 200
        response.raw = io.BytesIO(raw)
        return response
    monkeypatch.setattr(requests, "get", fetch)
    assert cli.artifact(job(), "previa") == report()
    meta["digest"] = "sha256:" + "0" * 64
    with pytest.raises(PublicError, match="SHA-256"):
        cli.artifact(job(), "previa")


class Fake:
    def __init__(self):
        self.data = report()
        self.active = report(sequence=1, version="tc-base-33-1")
        self.head = self.data["parent"]
        self.package = CONTENT
        self.uploaded = []
        self.activated = []
        self.active_commit = SHA

    def run(self, number):
        assert number == 52
        return job()

    def get(self, path):
        assert path == "/git/ref/heads/main"
        return {"object": {"sha": self.active_commit}}

    def artifact(self, run, name, target=None):
        if name == "previa":
            return self.data
        target.write_bytes(self.package)

    def send(self, cli, draft, path, verification):
        self.uploaded.append(path.read_bytes())

    def activate(self, cli, info, base):
        assert self.uploaded == [CONTENT]
        assert base == self.head
        self.activated.append(info)
        self.active = info


@pytest.fixture
def publication(monkeypatch, tmp_path):
    gh = Fake()
    monkeypatch.setattr(worker, "head", lambda client: (gh.head, gh.active))
    monkeypatch.setattr(worker, "activate", gh.activate)
    monkeypatch.setattr(worker, "release", gh.send)
    args = dict(approval=confirmation(job(), report()), group="financeiro", commit=SHA, folder=tmp_path, now=NOW)
    return gh, args


def test_publish_uses_exact_bytes_once_even_if_reply_was_lost(publication):
    cli, args = publication
    assert worker.publish(cli, **args)["status"] == "published"
    assert worker.publish(cli, **args)["status"] == "published"
    assert cli.uploaded == [CONTENT] and len(cli.activated) == 1


@pytest.mark.parametrize("cause", ["time", "code", "origin", "bytes", "approval", "group"])
def test_unapproved_changes_cannot_send_any_data(publication, cause):
    cli, args = publication
    if cause == "time":
        args["now"] += timedelta(hours=25)
    elif cause == "origin":
        cli.head = "d" * 40
    elif cause == "bytes":
        cli.package = b"modificado"
    elif cause == "approval":
        args["approval"] = "52-1-" + "b" * 64
    elif cause == "group":
        args["group"] = "credito"
    else:
        args["commit"] = "f" * 40
    with pytest.raises(PublicError):
        worker.publish(cli, **args)
    assert not cli.uploaded and not cli.activated


def test_racing_upload_does_not_activate(publication, monkeypatch):
    cli, args = publication
    def race(*values):
        cli.send(*values)
        cli.head = "e" * 40
    monkeypatch.setattr(worker, "release", race)
    with pytest.raises(PublicError):
        worker.publish(cli, **args)
    assert cli.uploaded and not cli.activated


@pytest.mark.parametrize("initial", [False, True])
def test_reference_writes_are_conditional_and_not_on_main(monkeypatch, initial):
    calls = []
    def record(method, path, **kwargs):
        calls.append((method, path, kwargs["json"]))
        return SimpleNamespace(json=lambda: {"sha": SHA})
    client = SimpleNamespace(request=record)
    monkeypatch.setattr(worker, "head", lambda gh: (SHA, report()))
    worker.activate(client, report(), None if initial else "b" * 40)
    assert calls[0][2]["tree"][0]["path"] == "ativa.json"
    assert calls[1][2]["parents"] == ([] if initial else ["b" * 40])
    method, path, body = calls[2]
    if initial:
        assert method == "POST" and body["ref"] == "refs/heads/dados-tomaconta"
    else:
        assert method == "PATCH" and path == "/git/refs/heads/dados-tomaconta" and body["force"] is False


def test_unconfirmed_release_never_touches_pointer(publication, monkeypatch):
    cli, args = publication
    monkeypatch.setattr(worker, "release", Mock(side_effect=PublicError("Falha na releitura")))
    with pytest.raises(PublicError):
        worker.publish(cli, **args)
    assert cli.activated == []


def test_zip_fails_closed_and_never_changes_active_until_verified(tmp_path, monkeypatch):
    archive = tmp_path / "demo.zip"
    original = tmp_path / "teste.json"
    original.write_bytes(CONTENT)
    logical = "data/cache/principal/metadata.json"
    pointer = report(**data.write_package({logical: original}, archive))
    store = LocalRevisionStore(tmp_path / "store")
    monkeypatch.setattr(data, "validate_read", lambda manager: {})
    def load(info, path):
        path.write_bytes(archive.read_bytes())
    active = data.install(store, pointer, fetch=load)
    assert active.resolve(logical).read_bytes() == CONTENT
    assert data.install(store, pointer, fetch=Mock(side_effect=AssertionError())) == active
    new = dict(pointer, sequence=3, version="tc-base-53-1")
    with pytest.raises(ValueError):
        data.install(store, new, fetch=lambda _, path: path.write_bytes(b"quebrado"))
    assert store.current().revision_id == active.revision_id
    monkeypatch.setattr(data, "validate_read", Mock(side_effect=ValueError("falha na conferência")))
    with pytest.raises(ValueError):
        data.install(store, new, fetch=load)
    assert store.current().revision_id == active.revision_id
    monkeypatch.delenv("TOMACONTA_OFFICIAL_STORE_DIR", raising=False)
    try:
        assert begin_official_read(public_snapshot=active) == active
        assert get_official_read_snapshot() == active
        assert get_official_read_snapshot(active.root) == active
        with writable_cache_context():
            assert get_official_read_snapshot() is None
    finally:
        begin_official_read()
    assert get_official_read_snapshot() is None


@pytest.mark.parametrize("invalid", ["../fora", "data/cache/abc/../../arquivo.json",
                                    "data/cache/abc/cache.pkl", ".env", ".streamlit/secrets.toml"])
def test_package_rejects_unknown_inputs(tmp_path, invalid):
    path = tmp_path / "fake.zip"
    with ZipFile(path, "w") as f:
        f.writestr(invalid, CONTENT)
    info = report(size=path.stat().st_size, sha256=data.digest(path))
    with pytest.raises(ValueError):
        data.unpack(path, info, tmp_path / "output")


def test_delta_catches_corrections_with_same_row_count_and_same_competence(tmp_path):
    before, after = tmp_path / "a", tmp_path / "b"
    frame = pd.DataFrame({"data": ["2025-04", "2025-04"], "serie": ["a", "b"], "valor": [0., 1.]})
    frame.to_parquet(before)
    frame.iloc[::-1].to_parquet(after)
    assert row_delta("mercado_credito_sgs", before, after)["modified"] == 0
    frame.loc[0, "valor"] = None
    frame.to_parquet(after)
    delta = row_delta("mercado_credito_sgs", before, after)
    assert delta["modified"] == 1 and delta["revisions"] == ["2025-04"]
    frame.loc[0, "serie"] = "b"
    frame.to_parquet(after)
    with pytest.raises(PublicError):
        row_delta("mercado_credito_sgs", before, after)


def test_individual_spb_period_loss_is_blocked(tmp_path):
    before, after = tmp_path / "a", tmp_path / "b"
    frame = pd.DataFrame({"trimestre": [202601, 202602], "valor": [10, 20]})
    frame.to_parquet(before)
    frame.iloc[1:].to_parquet(after)
    with pytest.raises(PublicError):
        payment_delta(before, after)


@pytest.mark.parametrize("source", list(data.SOURCES))
def test_native_adapters_get_valid_options_and_spb_rechecks_sources(monkeypatch, tmp_path, source):
    from tools import update_caches_cli as cli
    def check(args, manager):
        cli._validate_cli_inputs(args, manager)
        assert args.tipo == [data.SOURCES[source]]
        assert args.modo == ("overwrite" if source == "pagamentos" else "incremental")
        return 0
    monkeypatch.setattr(cli, "_execute", check)
    other_source(tmp_path, source)


def test_missing_native_source_blocks_no_matter_what_the_gates_say():
    with pytest.raises(ValueError, match="scr_data"):
        data.validate_read(SimpleNamespace(listar_caches=lambda: []))


def test_public_mode_does_not_override_private_or_maintenance(monkeypatch):
    monkeypatch.setenv("TOMACONTA_UPDATE_API_URL", "https://servico.example/")
    assert not reader.public_mode()
    monkeypatch.delenv("TOMACONTA_UPDATE_API_URL")
    monkeypatch.setenv("TOMACONTA_LOCAL_MAINTENANCE", "1")
    assert not reader.public_mode()

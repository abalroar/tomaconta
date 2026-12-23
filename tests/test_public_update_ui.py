"""Uso da aba pública no Streamlit real, com um serviço de automação de teste."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

from tabs import public_update as panel
from tests.test_prudential_analysis import simple_sources  # noqa: F401
from tests.test_public_base import job, report
from utils.ifdata_cache import public_reader as reader
from utils.ifdata_cache.public_actions import confirmation, PublicError


def button(app, label):
    assert not app.exception
    return next(b for b in app.button if b.label == label)


@pytest.fixture
def ui(monkeypatch, tmp_path):
    config = {"TOMACONTA_ADMIN_PASSWORD": secrets.token_urlsafe(), "TOMACONTA_ACTIONS_TOKEN": secrets.token_urlsafe()}
    monkeypatch.setattr(reader, "setting", lambda k: config.get(k, ""))
    for key in ("TOMACONTA_OFFICIAL_STORE_DIR", "TOMACONTA_UPDATE_API_URL", "TOMACONTA_UPDATE_API_TOKEN"):
        monkeypatch.delenv(key, raising=False)
    created = datetime.now(timezone.utc).isoformat()
    preview = report(created=created, previous=None, sequence=1, parent=None)
    jobs = {52: job(created_at=created), 53: job(53, created_at=created, display_title="publicar · financeiro")}
    sent = []
    class Service:
        def __init__(self, token):
            assert token == config["TOMACONTA_ACTIONS_TOKEN"]

        def dispatch(self, group, approval):
            sent.append((group, approval))
            return 53 if approval else 52

        def history(self):
            return [jobs[52]]

        def run(self, number):
            return jobs[number]

        def artifact(self, run, name):
            assert name == "previa"
            return preview if run["id"] == 52 else dict(preview, status="published")

    monkeypatch.setattr(panel, "GitHub", Service)
    app = AppTest.from_string("""
import streamlit as st
from tabs.atualizar_base import render
from utils.ifdata_cache.public_reader import setting
from utils.ifdata_cache import CacheManager
from pathlib import Path
render({"_senha_admin_configurada": lambda: setting("TOMACONTA_ADMIN_PASSWORD"),
        "get_cache_manager": lambda: CacheManager(Path(st.session_state["directory"])),
        "_official_read_snapshot": st.session_state.get("snapshot")})
""", default_timeout=20)
    app.session_state["directory"] = str(tmp_path)

    def login():
        app.run()
        assert not app.exception
        app.text_input[0].set_value(config["TOMACONTA_ADMIN_PASSWORD"])
        button(app, "Entrar").click().run()
        assert not app.exception
        return app
    return SimpleNamespace(app=app, config=config, sent=sent, login=login, preview=preview, jobs=jobs, service=Service)


def test_anonymous_and_wrong_password_cannot_submit(ui):
    app = ui.app.run()
    assert not app.exception and len(app.text_input) == 1
    app.text_input[0].set_value("erro")
    button(app, "Entrar").click().run()
    assert app.error and not ui.sent and not app.selectbox
    ui.config.clear()
    app.run()
    assert not app.exception and not app.text_input and not app.button
    assert any("modo de consulta" in c.value for c in app.caption)


def test_no_generic_token_or_local_fallback(ui):
    ui.config.pop("TOMACONTA_ACTIONS_TOKEN")
    ui.config["GITHUB_PAT"] = secrets.token_urlsafe()
    app = ui.login()
    assert not app.selectbox and not ui.sent and not reader.actions_token()
    assert "Atualizar pelo GitHub" in [b.label for b in app.get("link_button")]


def test_pause_disables_public_reads_and_writes(ui, monkeypatch):
    ui.config["TOMACONTA_PUBLIC_UPDATES"] = "0"
    monkeypatch.setattr(reader, "sync_public", lambda: pytest.fail("leitura remota"))
    assert reader.public_read() == (None, None)
    app = ui.app.run()
    assert not app.exception and not app.button and not app.text_input and not ui.sent


def test_explicit_publication_and_receipt_do_not_claim_the_site_is_ready_before_read(ui):
    app = ui.login()
    assert len(app.selectbox[0].options) == 8
    button(app, "Consultar BCB").click().run()
    assert ui.sent == [("financeiro", "")]
    button(app, "Publicar 3T26 no site").click().run()
    assert ui.sent[-1] == ("financeiro", confirmation(ui.jobs[52], ui.preview))
    assert not app.exception and "pendente" in app.info[0].value
    app.session_state["snapshot"] = SimpleNamespace(manifest={"metadata": {
        "public": dict(ui.preview, published=datetime.now(timezone.utc).isoformat())}})
    app.run()
    assert not app.exception and "Versão 1 em uso" in app.success[0].value
    button(app, "Encerrar acesso").click().run()
    assert app.text_input and not app.selectbox and len(ui.sent) == 2


def test_history_revisions_need_explicit_acknowledgement(ui):
    ui.preview["changes"][0].update(before="202609", modified=2, revisions=["3/2026"])
    app = ui.login()
    button(app, "Abrir pedido").click().run()
    assert not ui.sent and button(app, "Publicar revisão no site").disabled
    app.checkbox[0].check().run()
    assert not button(app, "Publicar revisão no site").disabled
    button(app, "Manter versão atual").click().run()
    assert not app.exception and not ui.sent
    button(app, "Consultar BCB")


@pytest.mark.parametrize("reason", ["expired", "older", "review", "unchanged", "failed", "running"])
def test_no_publish_for_ineligible_previews(ui, reason):
    if reason == "expired":
        ui.preview["created"] = (datetime.now(timezone.utc) - timedelta(days=1, minutes=1)).isoformat()
    elif reason == "older":
        ui.preview["previous"] = "tc-base-50-1"
    elif reason == "review":
        ui.preview.update(status="review", checks=[dict(blocked=1, review=[], month="202609",
                                                       institutions=5, checks=10, warnings=1)])
    elif reason == "failed":
        ui.jobs[52]["conclusion"] = "failure"
        ui.preview.update(status="blocked", message="Falha na consulta")
    elif reason == "running":
        ui.jobs[52].update(conclusion=None, status="in_progress")
    elif reason == "unchanged":
        ui.preview["status"] = "unchanged"
    app = ui.login()
    button(app, "Consultar BCB").click().run()
    assert not app.exception and not any(b.label.startswith("Publicar") for b in app.button)
    assert not any("indisponível" in msg.value for msg in app.warning)
    assert len(ui.sent) == 1


def test_password_rotation_revokes_open_session(ui):
    app = ui.login()
    ui.config["TOMACONTA_ADMIN_PASSWORD"] = secrets.token_urlsafe()
    button(app, "Consultar BCB").click().run()
    assert app.text_input and not app.selectbox and not ui.sent


def test_automation_unavailable_does_not_schedule_a_local_job(ui, monkeypatch):
    def fail(*args):
        raise PublicError("Histórico indisponível")
    monkeypatch.setattr(ui.service, "history", fail)
    app = ui.login()
    assert app.warning[0].value == "Histórico indisponível" and not ui.sent


def test_daily_windows_inside_the_same_month_are_not_revisions():
    data = report(changes=[dict(source="taxas_juros_historico", before="2026-11-23", after="2026-11-27",
                               added=32, modified=0, removed=0, revisions=[], new_periods=["2026-11-27"])])
    rows, periods, historical, target = panel._impact(data)
    assert not historical and rows[0]["Antes"] == "23/11/26" and target == "27/11/26"
    assert periods[0]["Períodos novos"] == target
    assert panel.display_period("20263", "spb_meios_pagamento") == "3T26"
    assert panel.display_period("3/2026", "capital") == "3T26"
    assert panel.display_period("202609", "bloprudencial") == "set/26"
    assert panel.display_period(None, "capital") == "N/D"


def test_update_all_keeps_upload_failure_visible(tmp_path):
    from tools.update_all import run_plan
    failed = {"status": "updated", "publication": {"status": "failed", "error": "sem acesso"}}
    run = SimpleNamespace(returncode=0, stdout=json.dumps(failed), stderr="")
    result = run_plan(tmp_path, [{"name": "Teste", "command": ["update_financial_analysis.py"]}], runner=lambda *a, **k: run)
    assert result["status"] == "failed" and result["steps"][0]["detail"] == "sem acesso"


def test_financial_sign_preserved():
    from tabs.financial_update_panel import _money
    assert _money(-2e9) == "−R$ 2,00 bi"
    assert _money(2e9) == "+R$ 2,00 bi"


def test_quarter_review_not_hidden_by_more_recent_month(simple_sources):
    """Mês COSIF posterior ao trimestre. Balanço e decisões são locais e fictícios."""
    from unittest.mock import patch
    import pandas as pd
    from utils.ifdata_cache import CacheManager, financial_analysis_update as rotina
    from utils.ifdata_cache.bloprudencial_ingest import ingest_source
    from utils.ifdata_cache.financial_analysis_review import pending_items
    from utils.ifdata_cache import release_ops

    # A conta nova de despesa e a contrapartida de receita se compensam no lucro.
    junho = simple_sources
    base = junho[junho.DOCUMENTO == "4060"].copy()
    novos = pd.concat([
        base,
        base.iloc[:1].assign(CONTA="8197000009", NOME_CONTA="Nova", SALDO=-2e8),
        base.iloc[:1].assign(CONTA="7197000000", NOME_CONTA="Par", SALDO=2e8),
    ], ignore_index=True)
    for grupo, valor in [("8000000002", -2e8), ("8100000005", -2e8),
                         ("7000000003", 2e8), ("7100000006", 2e8)]:
        novos.loc[novos.CONTA == grupo, "SALDO"] += valor

    with TemporaryDirectory() as pasta:
        raiz = Path(pasta) / "origem"
        raiz.mkdir()
        csv = Path(pasta) / "BCB.csv"
        for mes, quadro in [("202606", junho), ("202609", novos), ("202610", novos)]:
            quadro.assign(DATA_BASE=mes).rename(columns={"DATA_BASE": "#DATA_BASE"}).to_csv(
                csv, sep=";", decimal=",", index=False)
            if mes == "202609":
                # Controle. A entrada do trimestre, isoladamente, pede revisão.
                controle, _ = rotina.update(raiz, csv=csv, offline=True)
                assert controle["status"] == "needs_review", controle
            if mes != "202610":
                # Carga histórica de teste sem decisão, como uma base importada.
                ingest_source(csv, raiz)

        # Simula o calendário da fonte, a coleta IF.data e o recálculo derivado.
        # A conferência de contas e o cálculo das pendências são da aplicação.
        resposta = SimpleNamespace(raise_for_status=lambda: None, json=lambda: [{"dt": "202609"}])
        with (patch.object(rotina.requests, "get", return_value=resposta),
              patch.object(CacheManager, "extrair_periodos_com_salvamento",
                           return_value=SimpleNamespace(sucesso=True, metadata={})),
              patch.object(release_ops, "materialize_for_publication", return_value=[])):
            previa, _ = rotina.update(raiz, csv=csv, check_only=True)
            aplicacao, _ = rotina.update(raiz, csv=csv)
        assert "error" not in previa and "error" not in aplicacao, (previa, aplicacao)
        trimestre = previa["ifdata_validation"]
        assert len(pending_items(trimestre["review"], set())) == 2
        assert len(previa["pending_review"]) == 2
        assert aplicacao["status"] == "needs_review" and not aplicacao.get("promoted")

"""Seguros na tela Atualizar Base: situação, disparo do robô e falha explicada."""
from types import SimpleNamespace

import pytest

from scripts import build_susep as B
from tabs import susep_update
from tests.test_public_update_ui import button, ui  # noqa: F401
from utils.ifdata_cache import public_actions as acoes

SITE = {"competencia": 202611, "etag": "novo", "publicado": "Mon, 21 Dec 2026 03:41:13 GMT"}


def execucao(numero=90, **trocas):
    repo = {"full_name": acoes.REPO}
    return {"id": numero, "event": "workflow_dispatch", "head_branch": "main", "head_repository": repo, "repository": repo,
            "path": ".github/workflows/atualizar_susep.yml", "status": "completed", "conclusion": "success",
            "created_at": "2026-12-23T12:00:00Z", "html_url": "https://github.com/x", **trocas}


@pytest.fixture
def seguros(ui, monkeypatch):  # noqa: F811
    estado = SimpleNamespace(site={"em_uso": 202610, "site": SITE, "mes_novo": True, "arquivo_novo": True},
                             run=execucao(), motivo="", pedidos=[])
    monkeypatch.setattr(B, "verificar", lambda: estado.site)
    monkeypatch.setattr(susep_update, "meta", lambda: {
        "competencia_final": 202610, "competencia_anterior": 202609, "etag": "velho", "companhias_ultimo_mes": 205,
        "gerado_em": "2026-12-20T12:00:00+00:00", "revisoes": [{"ano": 2025, "antes": 100e9, "depois": 101e9}]})
    ui.service.susep_run = lambda self, numero=None: estado.run

    def iniciar(self, aceitar=False):
        estado.pedidos.append(aceitar)
        estado.run = execucao(91, status="in_progress", conclusion=None)
        return 91

    ui.service.susep_start = iniciar
    ui.service.motivo = lambda self, run: estado.motivo
    susep_update._site.clear()
    app = ui.login()
    app.selectbox(key="tc_base_group").set_value("seguros").run()
    assert not app.exception
    yield SimpleNamespace(app=app, estado=estado)
    susep_update._site.clear()


def test_mes_novo_aparece_e_um_clique_aciona_o_robo(seguros):
    app = seguros.app
    assert "publicou nov/26" in app.info[0].value and "out/26" in app.info[0].value
    assert any("de set/26 para out/26" in c.value for c in app.caption)
    button(app, "Atualizar seguros").click().run()
    assert seguros.estado.pedidos == [False]
    assert any("em andamento" in i.value for i in app.info)
    assert button(app, "Atualizar seguros").disabled


def test_base_em_dia(seguros):
    seguros.estado.site = {"em_uso": 202611, "site": SITE, "mes_novo": False, "arquivo_novo": False}
    susep_update._site.clear()
    seguros.app.run()
    assert "Em dia" in seguros.app.success[0].value


def test_revisao_barrada_mostra_o_motivo_e_so_entra_com_aceite(seguros):
    seguros.estado.run = execucao(conclusion="failure")
    seguros.estado.motivo = "A base nova não passou na conferência e a atual foi mantida: o prêmio de 2020 mudou +5,0%."
    app = seguros.app.run()
    assert "2020 mudou" in app.error[0].value
    app.checkbox(key="tc_susep_aceitar").check().run()
    button(app, "Atualizar seguros").click().run()
    assert seguros.estado.pedidos == [True]


def test_site_da_susep_fora_do_ar_nao_derruba_a_tela(seguros, monkeypatch):
    def fora():
        raise B.ErroSusep("O site da Susep não respondeu (URLError).")
    monkeypatch.setattr(B, "verificar", fora)
    susep_update._site.clear()
    app = seguros.app.run()
    assert not app.exception and "não respondeu" in app.warning[0].value
    button(app, "Atualizar seguros")


def test_cliente_so_aceita_execucoes_do_robo_na_main(monkeypatch):
    gh, enviados = acoes.GitHub("x"), []
    linhas = [execucao(1, head_branch="outro"), execucao(2, path=acoes.PATH), execucao(3, event="pull_request"), execucao(4, event="schedule")]
    monkeypatch.setattr(gh, "get", lambda caminho, **k: {"workflow_runs": linhas})
    assert gh.susep_run()["id"] == 4
    monkeypatch.setattr(gh, "request", lambda metodo, caminho, **k: enviados.append((caminho, k["json"])) or SimpleNamespace(status_code=204))
    assert gh.susep_start(True) is None
    assert enviados == [("/actions/workflows/atualizar_susep.yml/dispatches",
                         {"ref": "main", "inputs": {"motivo": "tela Atualizar Base", "aceitar_revisao": "true"}})]
    assert not acoes.valid_run(execucao())  # o robô de seguros não passa por uma consulta do BC


def test_motivo_ignora_o_codigo_de_saida(monkeypatch):
    gh = acoes.GitHub("x")
    monkeypatch.setattr(gh, "get", lambda caminho, **k: {"jobs": [{"id": 7}]} if caminho.endswith("/jobs") else [
        {"annotation_level": "failure", "message": "Process completed with exit code 1."},
        {"annotation_level": "failure", "message": "o prêmio de 2020 mudou"}])
    assert gh.motivo({"id": 1}) == "o prêmio de 2020 mudou"

    def negado(*a, **k):
        raise acoes.PublicError("sem acesso")
    monkeypatch.setattr(gh, "get", negado)
    assert gh.motivo({"id": 1}) == ""

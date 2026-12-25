"""Sites fora do ar não prendem a tela, e a falha não esconde dado novo por horas."""
import threading
import time
from types import SimpleNamespace

import pytest
import requests

from utils import consulta_externa as ce


@pytest.fixture(autouse=True)
def limpa(monkeypatch):
    relogio = SimpleNamespace(agora=1000.0)
    monkeypatch.setattr(ce, "_FALHAS", {})
    monkeypatch.setattr(ce, "_TRAVAS", {})
    monkeypatch.setattr(ce, "time", SimpleNamespace(monotonic=lambda: relogio.agora))
    return relogio


def test_falha_vale_cinco_minutos_e_depois_o_dado_novo_aparece(limpa):
    chamadas, no_ar = [], []

    def consulta():
        chamadas.append(1)
        if not no_ar:
            raise requests.ConnectTimeout("sem resposta")
        return "4T26"
    assert [ce.consultar("k", consulta, padrao="") for _ in range(5)] == [""] * 5
    assert len(chamadas) == 1
    no_ar.append(1)
    limpa.agora += ce.PRAZO_FALHA - 1
    assert ce.consultar("k", consulta, padrao="") == ""
    limpa.agora += 1
    assert ce.consultar("k", consulta, padrao="") == "4T26"


def test_sessoes_simultaneas_esperam_uma_tentativa_so():
    chamadas, resultados = [], []

    def fora_do_ar():
        chamadas.append(1)
        time.sleep(0.2)
        raise OSError("fora do ar")
    sessoes = [threading.Thread(target=lambda: resultados.append(ce.consultar("k", fora_do_ar, padrao=[]))) for _ in range(5)]
    [s.start() for s in sessoes]
    [s.join() for s in sessoes]
    assert len(chamadas) == 1 and resultados == [[]] * 5


def test_resposta_parcial_aproveita_as_fontes_que_responderam():
    def parcial():
        raise ce.RespostaParcial(["itau"], "bb sem resposta")
    assert ce.consultar("k", parcial, padrao=[]) == ["itau"]
    assert ce.consultar("k", parcial, padrao=[]) == ["itau"]


ZIP, HTML = {"Content-Type": "application/x-zip-compressed"}, {"Content-Type": "text/html; charset=utf-8"}


@pytest.mark.parametrize("bloqueia_head", [False, True])
def test_html_com_status_200_nao_vira_mes_publicado(monkeypatch, limpa, bloqueia_head):
    """O BCB às vezes responde 200 com HTML até para mês inexistente; o mês real entra na consulta seguinte."""
    import app1

    app1._sondar_periodos_bloprudencial_bcb.clear()
    tipos, consultas = {"202610": HTML, "202611": HTML}, []

    def responder(url, **_):
        mes = url.rsplit("/", 1)[1][:6]
        consultas.append(mes)
        tipo = tipos[mes]
        return SimpleNamespace(status_code=200 if tipo else 404, headers=tipo or HTML, close=lambda: None)

    monkeypatch.setattr(app1.requests, "get", responder)
    monkeypatch.setattr(app1.requests, "head", (lambda url, **_: SimpleNamespace(status_code=403, headers=HTML))
                        if bloqueia_head else responder)
    monkeypatch.setattr(app1, "_candidatos_sondagem_bloprudencial", lambda periodos: ("202610", "202611"))
    locais = ["202608", "202609"]
    assert app1._somar_periodos_publicados_bcb(locais) == locais
    assert app1._somar_periodos_publicados_bcb(locais) == locais and len(consultas) == 2
    tipos.update({"202610": ZIP, "202611": None})
    limpa.agora += ce.PRAZO_FALHA
    assert app1._somar_periodos_publicados_bcb(locais) == [*locais, "202610"]
    app1._sondar_periodos_bloprudencial_bcb.clear()


def test_mes_novo_do_bcb_aparece_e_queda_nao_vira_ausencia(monkeypatch, limpa):
    import app1

    app1._sondar_periodos_bloprudencial_bcb.clear()
    estado = {"no_ar": False}

    def head(url, **kwargs):
        assert kwargs["timeout"] == ce.PRAZO_TELA
        if not estado["no_ar"]:
            raise requests.ConnectTimeout("sem resposta")
        return SimpleNamespace(status_code=200 if "202610" in url else 404, headers=ZIP)
    monkeypatch.setattr(app1.requests, "head", head)
    monkeypatch.setattr(app1, "_candidatos_sondagem_bloprudencial", lambda periodos: ("202610", "202611"))
    locais = ["202608", "202609"]
    assert app1._somar_periodos_publicados_bcb(locais) == locais
    estado["no_ar"] = True
    limpa.agora += ce.PRAZO_FALHA
    assert app1._somar_periodos_publicados_bcb(locais) == [*locais, "202610"]
    app1._sondar_periodos_bloprudencial_bcb.clear()


def test_grandes_bancos_mostra_quem_respondeu_e_consulta_sem_repetir(monkeypatch):
    import tabs.grandes_bancos as T

    T.novidades.clear()

    def listar(banco, ano, *, tela=False):
        assert tela
        if banco == "bb":
            raise requests.ConnectTimeout("sem resposta")
        return [{"periodo": "4T26", "tipo": "series", "data": "2027-02-05"}]
    monkeypatch.setattr(T.fetch, "listar", listar)
    assert T.novidades({"itau": "3T26", "bb": "3T26"}) == [("itau", "4T26", "2027-02-05")]
    assert T.fetch.SESSAO_TELA.get_adapter("https://x").max_retries.total == 0
    assert T.fetch.SESSAO.get_adapter("https://x").max_retries.total == 3
    T.novidades.clear()


def test_aviso_do_sgs_faz_uma_tentativa(monkeypatch):
    import tabs.mercado_credito as M
    from utils import sgs_credit_providers

    M._competencia_publicada_no_bcb.clear()
    chamadas = []

    def get(url, **kwargs):
        chamadas.append(kwargs["timeout"])
        raise requests.ConnectTimeout("sem resposta")
    monkeypatch.setattr(sgs_credit_providers.requests, "get", get)
    assert ce.consultar("sgs", M._competencia_publicada_no_bcb) is None
    assert chamadas == [ce.PRAZO_TELA]


def test_taxas_faz_uma_tentativa(monkeypatch):
    from utils.ifdata_cache import taxas_juros_historico as H

    chamadas = []

    def get(url, **kwargs):
        chamadas.append(url)
        raise requests.ConnectTimeout("sem resposta")
    monkeypatch.setattr(H.requests, "get", get)
    with pytest.raises(RuntimeError):
        H.ultima_janela_taxas_juros_bc(timeout=ce.PRAZO_TELA)
    assert len(chamadas) == 1

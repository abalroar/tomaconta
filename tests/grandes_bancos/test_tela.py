"""A tela abre todas as vistas com a base publicada, sem rede (listagem dos RIs e GitHub simulados)."""
import pytest
from streamlit.testing.v1 import AppTest

SCRIPT = '''
import streamlit as st
from grandes_bancos.gdes import fetch
import tabs.grandes_bancos as T
fetch.listar = lambda banco, ano: []
T.ultima_rodada = lambda: None
T._token = lambda: ""
T.novidades.clear()
for k, v in st.session_state.get("_preparo", {}).items():
    st.session_state[k] = v
T.render()
'''

VISTAS = [("Visão geral", None), ("Resultado", "Máscara de resultado"), ("Resultado", "Rentabilidade e eficiência"),
          ("Resultado", "Capital e alavancagem"), ("Crédito", "Inadimplência"), ("Crédito", "Cobertura e estágio 3"),
          ("Crédito", "Custo de crédito"), ("Crédito", "Painel de crédito"), ("Carteira", "Comparativo entre bancos"),
          ("Carteira", "Por banco"),
          ("Carteira", "Evolução"), ("Setores", "Panorama dos setores"), ("Setores", "Setor a setor"), ("Setores", "Um setor"),
          ("Setores", "Entre bancos"), ("Setores", "Um banco"), ("Setores", "O que entra na CRB"),
          ("Resultado", "Números revisados"), ("Guidance", None), ("Fontes e atualização", None)]


@pytest.mark.parametrize("secao,vista", VISTAS)
def test_vista_abre_sem_erro(secao, vista):
    app = AppTest.from_string(SCRIPT, default_timeout=60)
    app.session_state["_preparo"] = {"gb_secao": secao, **({f"gb_vista_{secao}": vista} if vista else {})}
    app.run()
    assert not app.exception, app.exception
    assert any("Grandes Bancos" in m.value for m in app.markdown)
    if secao != "Fontes e atualização":
        assert any("<table" in m.value for m in app.markdown), "sem tabela"


def test_novidade_aparece_na_tela():
    app = AppTest.from_string('''
import streamlit as st
from grandes_bancos.gdes import fetch
import tabs.grandes_bancos as T
fetch.listar = lambda banco, ano: ([{"periodo": "4T26", "tipo": "series", "data": "2027-02-05"}] if banco == "itau" else [])
T.ultima_rodada = lambda: None
T.disparar = lambda motivo: (True, "ok")
T.novidades.clear(); T._disparos.clear()
T.render()
''', default_timeout=60)
    app.run()
    assert not app.exception
    texto = " ".join(m.value for m in app.markdown)
    assert "Itaú publicou o 4T26 em 05/02" in texto
    assert "entra sozinha" in texto


def test_disparo_automatico_respeita_o_intervalo(monkeypatch):
    import tabs.grandes_bancos as T

    T._disparos.clear()
    chamadas = []
    monkeypatch.setattr(T, "disparar", lambda motivo: (chamadas.append(motivo) or (True, "ok")))
    novos = [("itau", "4T26", "2027-02-05")]
    assert "entra sozinha" in T.disparo_automatico(novos)
    assert "entra sozinha" in T.disparo_automatico(novos)          # mesma novidade: não dispara de novo
    assert chamadas == ["novidade: Itaú 4T26"]
    T.disparo_automatico(novos + [("bb", "4T26", "2027-02-12")])   # novidade nova: dispara
    assert len(chamadas) == 2
    monkeypatch.setenv("TOMACONTA_GDES_AUTODISPARO", "0")
    assert T.disparo_automatico([("bradesco", "4T26", "2027-02-01")]) == ""
    assert len(chamadas) == 2

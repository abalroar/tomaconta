"""Criar uma carteira nunca pode abrir nem alterar a de outra pessoa."""
import json
from types import SimpleNamespace

import pytest
from streamlit.delta_generator import DeltaGenerator
from streamlit.testing.v1 import AppTest

from tabs import cockpit, peers_table
from utils import cockpit_store

IDENTITIES = {"BANCO A": "1", "BANCO B": "2"}


def _screen():
    import streamlit as st
    from tabs import cockpit as screen

    screen.render(st.session_state["api_teste"])


@pytest.fixture
def store(tmp_path):
    saved = cockpit_store.LocalStore(tmp_path)
    saved.write(cockpit_store.upsert(cockpit_store.empty(), "Matheus Prates", ["BANCO A"], IDENTITIES), None, "")
    return saved


@pytest.fixture
def app(monkeypatch, tmp_path, store):
    monkeypatch.setattr(peers_table, "_identities", lambda path, token: IDENTITIES)
    # O AppTest não consegue reenviar um segmented_control de texto; a direção não interessa aqui.
    monkeypatch.setattr(DeltaGenerator, "segmented_control", lambda self, *args, **kwargs: kwargs.get("default"))
    cockpit._read_portfolios.clear()
    at = AppTest.from_function(_screen, default_timeout=30)
    at.session_state["api_teste"] = {
        "APP_DIR": tmp_path,
        "_obter_token_github": lambda: (None, None),
        "_garantir_cache_telas_criticas": lambda menu: True,
        "_cache_version_token": lambda name: "t",
        "_get_peers_filters_context": lambda token: {"bancos_todos": list(IDENTITIES)},
        "get_cache_manager": lambda: SimpleNamespace(get_cache=lambda name: SimpleNamespace(read_data_file="x")),
        "ordenar_bancos_com_alias": lambda banks, aliases: banks,
        "_carregar_cache_relatorio_slice": lambda *args, **kwargs: None,
    }
    yield at.run()
    cockpit._read_portfolios.clear()


def _create(app, name):
    app.text_input(key="cockpit_new_name").set_value(name)
    return next(button for button in app.button if button.label == "Criar").click().run()


def _banks(store):
    return {item["nome"]: [member["label"] for member in item["membros"]] for item in store.read()[0]["carteiras"]}


def test_selector_only_lists_saved_portfolios(app):
    assert not app.exception
    assert app.selectbox(key="cockpit_name").options == ["Matheus Prates"]
    assert app.selectbox(key="cockpit_name").value is None
    assert not app.selectbox(key="cockpit_name").proto.accept_new_options


def test_new_name_opens_an_empty_portfolio_and_saves_apart(app, store):
    before = json.dumps(store.read()[0]["carteiras"][0])
    _create(app, "  Teste ")
    assert not app.exception
    assert app.selectbox(key="cockpit_name").value == "Teste"
    assert app.multiselect(key="cockpit_banks_teste").value == []
    assert _banks(store) == {"Matheus Prates": ["BANCO A"]}
    app.multiselect(key="cockpit_banks_teste").select("BANCO B").run()
    app.button(key="cockpit_save").click().run()
    assert not app.exception
    assert _banks(store) == {"Matheus Prates": ["BANCO A"], "Teste": ["BANCO B"]}
    assert json.dumps(store.read()[0]["carteiras"][0]) == before
    assert app.selectbox(key="cockpit_name").value == "Teste"
    assert app.selectbox(key="cockpit_name").options == ["Matheus Prates", "Teste"]
    assert app.button(key="cockpit_save").label == "Salvar alterações"


@pytest.mark.parametrize("name,message", [("matheus  PRATES", "Já existe"), ("   ", "Digite um nome")])
def test_existing_or_blank_names_are_refused(app, name, message):
    _create(app, name)
    assert message in app.error[0].value
    assert app.selectbox(key="cockpit_name").value is None


def test_choosing_another_portfolio_drops_the_unsaved_one(app):
    _create(app, "Teste")
    app.selectbox(key="cockpit_name").select("Matheus Prates").run()
    assert not app.exception
    assert app.selectbox(key="cockpit_name").options == ["Matheus Prates"]
    assert app.multiselect(key="cockpit_banks_matheus prates").value == ["BANCO A"]


def test_rename_follows_the_new_name_and_delete_clears_the_selector(app, store):
    app.selectbox(key="cockpit_name").select("Matheus Prates").run()
    app.text_input(key="cockpit_rename_matheus prates").set_value("Matheus P.").run()
    app.button(key="cockpit_rename_save").click().run()
    assert not app.exception
    assert app.selectbox(key="cockpit_name").value == "Matheus P."
    app.button(key="cockpit_delete").click().run()
    assert not app.exception
    assert app.selectbox(key="cockpit_name").value is None
    assert _banks(store) == {}

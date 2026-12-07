"""Preserva rotas, nomes e estado da navegação no cabeçalho."""
import ast
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

from utils.header_navigation import EXTERNAL_DESTINATIONS, NAVIGATION_GROUPS


def _app_assignments():
    tree = ast.parse(Path("app1.py").read_text())
    return tree, {
        target.id: ast.literal_eval(node.value)
        for node in tree.body if isinstance(node, ast.Assign)
        for target in node.targets
        if isinstance(target, ast.Name) and target.id in {
            "MENU_PRINCIPAL", "MENU_BCB", "MENU_SECUNDARIO",
        }
    }


def test_header_groups_keep_every_existing_route_and_name_exactly_once():
    _, menus = _app_assignments()
    destinations = [label for _, labels in NAVIGATION_GROUPS for label in labels if label not in EXTERNAL_DESTINATIONS]
    existing = [label for group in menus.values() for label in group]
    assert len(destinations) == len(set(destinations)) == 22
    assert set(destinations) == set(existing)


@pytest.mark.parametrize("destination", [label for _, labels in NAVIGATION_GROUPS for label in labels
                                         if label not in EXTERNAL_DESTINATIONS])
def test_header_selection_preserves_data_state_and_closes_previous_panel(destination):
    tree, menus = _app_assignments()
    callback = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                    and node.name == "_nav_para_menu")
    selected_banks = ["ITAU - PRUDENCIAL", "BRADESCO - PRUDENCIAL"]
    state = {"menu_atual": "Snapshot", "selected_banks": selected_banks,
             "snapshot_base": "Individual", "_header_nav_revision": 3}
    namespace = {"st": SimpleNamespace(session_state=state), **menus}
    exec(compile(ast.Module(body=[callback], type_ignores=[]), "app1.py", "exec"), namespace)
    namespace["_nav_para_menu"](destination)
    assert state["menu_atual"] == destination
    assert state["_user_selected_menu"] is True
    assert state["_header_nav_revision"] == 4
    assert state["selected_banks"] is selected_banks
    assert state["snapshot_base"] == "Individual"
    assert [state[key] for key in ("nav_main", "nav_bcb", "nav_sec")].count(destination) == 1


def test_native_header_widgets_navigate_from_desktop_and_mobile():
    app = AppTest.from_string('''
import streamlit as st
from utils.header_navigation import render_header_navigation
if "menu_atual" not in st.session_state:
    st.session_state.menu_atual = "Snapshot"
def navigate(destination):
    st.session_state.menu_atual = destination
    st.session_state.revision = st.session_state.get("revision", 0) + 1
render_header_navigation(st.session_state.menu_atual, "", navigate,
                         st.session_state.get("revision", 0))
st.write("Página: " + st.session_state.menu_atual)
''').run()
    assert not app.exception
    # Único destino externo: o estudo da indústria de FIDCs, no desktop e no celular.
    links = app.get("link_button")
    assert len(links) == 2
    assert {link.proto.url for link in links} == {"https://tomaconta-fidcs.streamlit.app/?section=industria"}
    app.button(key="header_nav_desktop_1_10").click().run()
    assert not app.exception
    assert app.session_state["menu_atual"] == "Carteira 4.966"
    app.button(key="header_nav_mobile_1_3").click().run()
    assert not app.exception
    assert app.session_state["menu_atual"] == "Tabela de Peers"
    assert app.session_state["revision"] == 2


def test_blocos_separam_sistema_instituicoes_e_pagamentos():
    grupos = dict(NAVIGATION_GROUPS)
    assert list(grupos) == ["Sist. Financeiro Nacional", "Instituições", "Setor de Pagamentos", "Ajuda e dados"]
    assert grupos["Sist. Financeiro Nacional"] == (
        "Estatísticas Crédito BC", "Seguros", "Dados da Indústria de FIDCs", "Grandes Bancos", "FGC · Res. 5.114")
    assert "Grandes Bancos" not in grupos["Instituições"]
    assert "Taxas de Juros por Produto" in grupos["Instituições"]
    assert "FGC · Res. 5.114" not in grupos["Instituições"]
    assert set(grupos["Setor de Pagamentos"]) == {"Pagamentos", "Peer Adquirentes", "Garantias de Arranjo"}
    assert EXTERNAL_DESTINATIONS == {
        "Dados da Indústria de FIDCs": "https://tomaconta-fidcs.streamlit.app/?section=industria"}


def test_links_antigos_continuam_abrindo():
    import ast as _ast
    tree = _ast.parse(Path("app1.py").read_text())
    funcao = next(n for n in tree.body if isinstance(n, _ast.FunctionDef) and n.name == "_normalizar_rotulo_menu")
    namespace = {}
    exec(compile(_ast.Module(body=[funcao], type_ignores=[]), "app1.py", "exec"), namespace)
    normalizar = namespace["_normalizar_rotulo_menu"]
    assert normalizar("Meios de Pagamento (SPB)") == "Pagamentos"
    # O nome exibido no menu também abre a tela.
    assert normalizar("Comparativo de Adquirentes") == "Peer Adquirentes"
    assert normalizar("Cockpit (Monitor de Carteira)") == "Cockpit"
    assert normalizar("Crédito por Porte (S1–S5)") == "Estatísticas Crédito BC"
    assert normalizar("FGC · Aderência às Resoluções 5.114 e 5.295") == "FGC · Res. 5.114"


def test_subtitulos_apontam_para_os_destinos_de_cada_bloco():
    from utils.header_navigation import NAVIGATION_SUBSECTIONS
    grupos = dict(NAVIGATION_GROUPS)
    assert set(NAVIGATION_SUBSECTIONS) <= {label for labels in grupos.values() for label in labels}
    # Bloco com subtítulo começa por um: nenhum item fica solto acima do primeiro.
    for labels in (grupos["Sist. Financeiro Nacional"], grupos["Instituições"]):
        assert labels[0] in NAVIGATION_SUBSECTIONS
    assert NAVIGATION_SUBSECTIONS["FGC · Res. 5.114"] == "Regulação"


def test_logo_volta_para_a_home():
    app = AppTest.from_string('''
import streamlit as st
from utils.header_navigation import HOME, render_header_navigation
if "menu_atual" not in st.session_state:
    st.session_state.menu_atual = "Snapshot"
def navigate(destination):
    st.session_state.menu_atual = destination
render_header_navigation(st.session_state.menu_atual, "", navigate)
''').run()
    app.button(key="header_nav_home").click().run()
    assert not app.exception
    assert app.session_state["menu_atual"] == "Sobre"

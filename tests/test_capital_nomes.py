"""O capital resolve nomes só com código e nome do Resumo, sem preparar a base inteira."""
from types import SimpleNamespace

import pandas as pd
import pytest

import app1
from utils.ifdata_cache.base import CacheResult


@pytest.fixture
def fontes(monkeypatch):
    quadros = {
        # A ordem dos períodos no arquivo não é cronológica e C2 muda de nome entre eles.
        "principal": pd.DataFrame({
            "CodInst": ["C2", "C1", None, "C2", "C3"],
            "Instituição": ["BANCO B NOVO", "BANCO A", "SEM CODIGO", "BANCO B ANTIGO", "123"],
            "Período": ["1/2026", "1/2026", "1/2026", "4/2025", "4/2025"],
            "Patrimônio Líquido": [1., 2., 3., 4., 5.],
        }),
        "capital": pd.DataFrame({
            "CodInst": ["C1", "C2", None, "C2", "C3"],
            "Instituição": ["[IF C1]", "[IF C2]", "SEM CODIGO", "[IF C2]", "[IF C3]"],
            "Período": ["1/2026", "1/2026", "1/2026", "4/2025", "4/2025"],
            "Capital Principal": [10., 20., 30., 40., 50.],
        }),
    }

    def carregar(nome):
        dados = quadros[nome]
        return CacheResult(dados is not None, "", dados=dados)

    def formato_antigo(nome):
        dados = quadros[nome]
        return None if dados is None else {p: dados[dados["Período"] == p].copy() for p in dados["Período"].unique()}

    gerente = SimpleNamespace(
        get_cache=lambda nome: SimpleNamespace(carregar=lambda: carregar(nome),
                                               carregar_formato_antigo=lambda: formato_antigo(nome)),
        carregar=lambda nome: CacheResult(False, ""),
    )
    monkeypatch.setattr(app1.st, "session_state", {})
    monkeypatch.setattr(app1, "_cache_file_token", lambda nome: f"{nome}-teste")
    monkeypatch.setattr(app1, "get_cache_manager", lambda: gerente)
    monkeypatch.setattr(app1, "build_institution_to_conglomerate_map", lambda *_: {})
    preparados = (app1._carregar_dados_periodos_preparados, app1._carregar_dados_capital_preparados)
    for funcao in preparados:
        funcao.clear()
    yield quadros
    for funcao in preparados:
        funcao.clear()


def _pela_base_completa(quadros, periodos):
    """O caminho anterior: a base preparada inteira como fonte de nomes."""
    preparados = app1._carregar_dados_periodos_preparados("ref", ()) or {}
    escolhidos = [p for p in quadros["capital"]["Período"].unique() if not periodos or p in periodos]
    capital = pd.concat(
        [quadros["capital"][quadros["capital"]["Período"].eq(p)] for p in escolhidos], ignore_index=True)
    return app1.resolver_nomes_instituicoes_capital(
        app1.normalizar_colunas_capital(capital), {}, None,
        {p: df for p, df in preparados.items() if not periodos or p in periodos},
    )


@pytest.mark.parametrize("periodos", [None, ("1/2026",), ("4/2025",), ("4/2025", "1/2026")])
def test_nomes_iguais_aos_da_base_completa(fontes, periodos):
    esperado = _pela_base_completa(fontes, periodos)
    obtido = app1._preparar_df_capital_base(periodos_filter=periodos)
    pd.testing.assert_frame_equal(obtido, esperado, check_exact=True)


def test_codigo_repetido_usa_o_periodo_mais_antigo_e_respeita_o_recorte(fontes):
    completo = app1._preparar_df_capital_base()
    assert completo["Instituição"].tolist()[:4] == ["BANCO A", "BANCO B ANTIGO", "SEM CODIGO", "BANCO B ANTIGO"]
    assert app1._preparar_df_capital_base(("1/2026",))["Instituição"].tolist()[1] == "BANCO B NOVO"


def test_nao_prepara_a_base_inteira_nem_guarda_na_sessao(fontes, monkeypatch):
    def falha(*_a, **_k):
        raise AssertionError("não deveria preparar o histórico completo")

    monkeypatch.setattr(app1, "_carregar_dados_periodos_preparados", falha)
    app1._preparar_df_capital_base()
    assert "dados_periodos" not in app1.st.session_state
    assert app1.st.session_state["cache_fonte"] == "local (cache preparado)"


def test_novo_resumo_aparece_no_proximo_calculo(fontes):
    assert app1._preparar_df_capital_base(("1/2026",))["Instituição"].iloc[0] == "BANCO A"
    fontes["principal"].loc[1, "Instituição"] = "BANCO A RENOMEADO"
    assert app1._preparar_df_capital_base(("1/2026",))["Instituição"].iloc[0] == "BANCO A RENOMEADO"


def test_sem_resumo_o_capital_continua_disponivel(fontes):
    fontes["principal"] = None
    esperado = _pela_base_completa(fontes, None)
    obtido = app1._preparar_df_capital_base()
    pd.testing.assert_frame_equal(obtido, esperado, check_exact=True)
    assert "cache_fonte" not in app1.st.session_state

import pandas as pd
import app1


def test_snapshot_resolve_listo_na_competencia_e_bloqueia_ambiguidade(monkeypatch):
    def lista(codigo):
        return pd.DataFrame({"Instituição": ["LISTO SCD"], "CodInst": [codigo]})
    dados = {"1/2026": lista("C0084930"), "2/2026": lista("C0088383")}
    monkeypatch.setattr(app1, "_carregar_dados_periodos_preparados", lambda *_: dados)
    monkeypatch.setattr(app1, "_cache_version_token", lambda *_: "")
    for _ in range(2):
        for periodo, base in dados.items():
            assert app1._codigo_comite_snapshot(None, "LISTO SCD", periodo) == base.CodInst.item()
        dados = dict(reversed(list(dados.items())))
    dados["2/2026"] = pd.concat(list(dados.values()))
    assert app1._codigo_comite_snapshot(None, "LISTO SCD", "2/2026") is None
    assert app1._codigo_comite_snapshot(None, "LISTO SCD", "3/2026") is None


def test_snapshot_usa_o_codigo_unico_do_nome_antes_de_a_base_trazer_codigos(monkeypatch):
    dados = {"4/2023": pd.DataFrame({"Instituição": ["BANCO A"], "CodInst": [None]}),
             "1/2026": pd.DataFrame({"Instituição": ["BANCO A"], "CodInst": ["C0080099"]})}
    monkeypatch.setattr(app1, "_carregar_dados_periodos_preparados", lambda *_: dados)
    monkeypatch.setattr(app1, "_cache_version_token", lambda *_: "")
    assert app1._codigo_comite_snapshot(None, "BANCO A", "4/2023") == "C0080099"
    dados["2/2026"] = pd.DataFrame({"Instituição": ["BANCO A"], "CodInst": ["C0099999"]})
    assert app1._codigo_comite_snapshot(None, "BANCO A", "4/2023") is None
    assert app1._codigo_comite_snapshot(None, "BANCO A", "2/2026") == "C0099999"

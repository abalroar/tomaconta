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

import app1


def test_capital_vazio_tem_motivo_e_recupera_na_nova_versao(monkeypatch):
    estado = {}
    chamadas = []
    monkeypatch.setattr(app1.st, "session_state", estado)
    token = ["1"]
    monkeypatch.setattr(app1, "_cache_version_token", lambda *_: token[0])
    def carregar(versao, *_):
        chamadas.append(versao)
        return {"1/2026": 1} if versao == "2" else None
    monkeypatch.setattr(app1, "_carregar_dados_capital_preparados", carregar)
    app1.carregar_dados_capital()
    app1.carregar_dados_capital()
    assert chamadas == ["1"] and estado["dados_capital_erro"]
    token[0] = "2"
    app1.carregar_dados_capital()
    assert estado["dados_capital"] and not estado.get("dados_capital_erro")

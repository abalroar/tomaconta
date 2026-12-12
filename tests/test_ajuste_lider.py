import app1


def test_cadastro_alternativo_sem_lider_inferido(tmp_path, monkeypatch):
    raiz = tmp_path / "data/bundled/conglomerados_reserva"
    raiz.mkdir(parents=True)
    (raiz / "BLOPRUDENCIAL.CSV").write_text(";;12345678000100;;Banco;C1;Grupo")
    monkeypatch.setattr(app1, "APP_DIR", tmp_path)
    assert app1._carregar_conglomerados_bloprudencial_fallback()[0]["participacoes"][0]["condicao"] == "PARTICIPANTE"

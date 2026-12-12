import app1


def test_arquivo_de_dre_ilegivel_informa_a_causa(tmp_path, monkeypatch):
    (tmp_path / "data").mkdir()
    (tmp_path / "data/dre_mapping.json").write_text("{")
    monkeypatch.setattr(app1, "APP_DIR", tmp_path)
    avisos = []
    monkeypatch.setattr(app1.st, "warning", avisos.append)
    app1._load_dre_mapping_payload.clear()
    try:
        assert app1._load_dre_mapping_payload() == []
        assert "dre_mapping.json" in avisos[0]
    finally:
        app1._load_dre_mapping_payload.clear()

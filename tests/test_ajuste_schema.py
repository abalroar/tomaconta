from types import SimpleNamespace
import app1
import pyarrow as pa


def test_diagnostico_com_artefato_sem_versao_serializa_no_streamlit(tmp_path, monkeypatch):
    cache = SimpleNamespace(arquivo_dados=tmp_path, arquivo_metadata=tmp_path)
    monkeypatch.setattr(app1, "get_cache_manager", lambda: SimpleNamespace(get_cache=lambda _: cache))
    monkeypatch.setattr(app1, "_cache_file_token", lambda *_: "r")
    monkeypatch.setattr(app1, "_published_artifact_identity_for_ui",
                        lambda nome, *_: {"schema_version": 2 if nome == "critical_screens" else None})
    _, linhas = app1._published_bundle_status_for_ui()
    assert pa.Table.from_pylist(linhas)["Schema"].to_pylist() == ["2", "N/D"]

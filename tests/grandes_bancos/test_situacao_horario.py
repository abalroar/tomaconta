"""Rodada sem mudança além do horário não altera os arquivos publicados (o workflow não abre PR vazio)."""
import json

from grandes_bancos.gdes import conferir, extrair


def _sit(hora: str, trimestre: str = "3T26") -> dict:
    return {"gerado_em": hora, "bancos": {"itau": {"trimestre": trimestre, "verificacoes": [], "a_conferir": [],
                                                    "confirmados": [], "sem_resultado": [], "arquivos": [], "lidos": 1}}}


def test_mantem_horario_quando_nada_muda(tmp_path, monkeypatch):
    monkeypatch.setattr(extrair, "OUT", tmp_path)
    conferir.gravar(_sit("2026-12-06T16:35"))
    antes = {f.name: f.read_bytes() for f in tmp_path.iterdir()}
    conferir.gravar(_sit("2026-12-06T20:54"))
    assert {f.name: f.read_bytes() for f in tmp_path.iterdir()} == antes


def test_atualiza_horario_quando_algo_muda(tmp_path, monkeypatch):
    monkeypatch.setattr(extrair, "OUT", tmp_path)
    conferir.gravar(_sit("2026-12-06T16:35"))
    conferir.gravar(_sit("2026-12-06T20:54", "4T26"))
    sit = json.loads((tmp_path / "situacao.json").read_text())
    assert sit["gerado_em"] == "2026-12-06T20:54"
    assert sit["bancos"]["itau"]["trimestre"] == "4T26"

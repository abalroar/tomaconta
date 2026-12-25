"""Hash e metadata só são reaproveitados enquanto o arquivo é o mesmo."""
import hashlib
import json
import os

import pytest

from utils.ifdata_cache import file_memo


@pytest.fixture(autouse=True)
def memo_limpo(monkeypatch):
    monkeypatch.setattr(file_memo, "_RACY_NS", 0)
    file_memo._MEMO.clear()
    yield
    file_memo._MEMO.clear()


def _contar(monkeypatch):
    lidos = []
    original = file_memo.json.loads
    monkeypatch.setattr(file_memo.json, "loads", lambda texto: lidos.append(1) or original(texto))
    return lidos


def test_reaproveita_enquanto_o_arquivo_nao_muda(tmp_path, monkeypatch):
    lidos = _contar(monkeypatch)
    arquivo = tmp_path / "m.json"
    arquivo.write_text('{"a": 1}')
    assert [file_memo.read_json_shared(arquivo) for _ in range(3)] == [{"a": 1}] * 3
    assert len(lidos) == 1


def test_mesmo_tamanho_e_mtime_restaurado_ainda_relê(tmp_path):
    arquivo = tmp_path / "dados.bin"
    arquivo.write_bytes(b"aaaa")
    antes = arquivo.stat()
    assert file_memo.file_sha256(arquivo) == hashlib.sha256(b"aaaa").hexdigest()
    arquivo.write_bytes(b"bbbb")
    os.utime(arquivo, ns=(antes.st_atime_ns, antes.st_mtime_ns))
    assert file_memo.file_sha256(arquivo) == hashlib.sha256(b"bbbb").hexdigest()


def test_troca_atomica_e_remocao(tmp_path):
    arquivo, novo = tmp_path / "m.json", tmp_path / "novo.json"
    arquivo.write_text('{"a": 1}')
    file_memo.read_json_shared(arquivo)
    novo.write_text('{"a": 2}')
    os.replace(novo, arquivo)
    assert file_memo.read_json_shared(arquivo) == {"a": 2}
    arquivo.unlink()
    with pytest.raises(FileNotFoundError):
        file_memo.read_json_shared(arquivo)


def test_arquivo_recem_gravado_nao_entra_na_memoria(tmp_path, monkeypatch):
    monkeypatch.setattr(file_memo, "_RACY_NS", 60_000_000_000)
    lidos = _contar(monkeypatch)
    arquivo = tmp_path / "m.json"
    arquivo.write_text('{"a": 1}')
    file_memo.read_json_shared(arquivo), file_memo.read_json_shared(arquivo)
    assert len(lidos) == 2


def test_json_invalido_falha_em_toda_leitura(tmp_path):
    arquivo = tmp_path / "m.json"
    arquivo.write_text("{quebrado")
    for _ in range(2):
        with pytest.raises(json.JSONDecodeError):
            file_memo.read_json_shared(arquivo)

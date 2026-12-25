"""Hash e metadata só são reaproveitados enquanto o arquivo é o mesmo."""
import copy
import hashlib
import json
import os
import pickle
from types import SimpleNamespace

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


def test_metadata_compartilhada_recusa_alteracao(tmp_path):
    arquivo = tmp_path / "m.json"
    conteudo = {"a": 1, "extra": {"periodos": ["3/2026"], "itens": [{"x": 1}]}}
    arquivo.write_text(json.dumps(conteudo))
    dado = file_memo.read_json_shared(arquivo)
    tentativas = (
        lambda: dado.update(a=2), lambda: dado.__setitem__("a", 2), lambda: dado.pop("a"), lambda: dado.setdefault("b", 1),
        lambda: dado["extra"]["periodos"].append("4/2026"), lambda: dado["extra"]["periodos"].sort(),
        lambda: dado["extra"]["itens"][0].clear(), lambda: dado["extra"]["itens"].__setitem__(0, None),
    )
    for tentativa in tentativas:
        with pytest.raises(TypeError, match="somente leitura"):
            tentativa()
    assert dado == conteudo and json.loads(json.dumps(dado)) == conteudo


@pytest.mark.parametrize("copiar", [copy.deepcopy, lambda d: pickle.loads(pickle.dumps(d))])
def test_copia_da_metadata_pode_ser_alterada(tmp_path, copiar):
    arquivo = tmp_path / "m.json"
    arquivo.write_text('{"extra": {"periodos": ["3/2026"]}}')
    copia = copiar(file_memo.read_json_shared(arquivo))
    copia["extra"]["periodos"].append("4/2026")
    copia["novo"] = 1
    assert type(copia["extra"]) is dict and file_memo.read_json_shared(arquivo) == {"extra": {"periodos": ["3/2026"]}}


def _corromper_sem_sinal(monkeypatch, arquivo, conteudo):
    """Bytes trocados com a mesma identidade no sistema de arquivos, como num defeito de disco."""
    marca = file_memo._stamp(arquivo.stat())
    arquivo.write_bytes(conteudo)
    monkeypatch.setattr(file_memo, "_stamp", lambda _: marca)


def test_corrupcao_sem_mudar_ctime_e_vista_na_reconferencia(tmp_path, monkeypatch):
    arquivo = tmp_path / "dados.parquet"
    arquivo.write_bytes(b"aaaa")
    certo = file_memo.file_sha256(arquivo)
    _corromper_sem_sinal(monkeypatch, arquivo, b"bbbb")
    assert file_memo.file_sha256(arquivo) == certo
    monkeypatch.setattr(file_memo, "_VALIDADE", 0)
    assert file_memo.file_sha256(arquivo) == hashlib.sha256(b"bbbb").hexdigest()


def test_gravacao_e_publicacao_sempre_leem_os_bytes(tmp_path, monkeypatch):
    from utils.ifdata_cache.base import BaseCache
    from utils.ifdata_cache.diagnostics import sha256_file
    from utils.ifdata_cache.update_state import locked_cache_update

    arquivo = tmp_path / "dados.parquet"
    arquivo.write_bytes(b"aaaa")
    antigo = file_memo.file_sha256(arquivo)
    _corromper_sem_sinal(monkeypatch, arquivo, b"bbbb")
    atual = hashlib.sha256(b"bbbb").hexdigest()

    @locked_cache_update
    def gravar(cache):
        return file_memo.file_sha256(arquivo)

    assert file_memo.file_sha256(arquivo) == antigo
    assert {BaseCache._sha256(arquivo), sha256_file(arquivo)} == {atual}
    assert gravar(SimpleNamespace(base_dir=tmp_path, config=SimpleNamespace(nome="teste"))) == atual

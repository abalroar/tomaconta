"""O Explorador COSIF só recorre ao ZIP mensal do BCB quando o parquet não tem o mês ou o documento."""
import io
from types import SimpleNamespace
import zipfile

import pandas as pd
import pytest

import app1
import utils.ifdata_cache as caches
from utils.ifdata_cache import bloprudencial
from utils.ifdata_cache.bloprudencial_cache import competencias_cobertas

ANTIGA, NOVA = "1100000002", "1200000001"


def _linha(mes, conta, documento="4060", saldo=10.0):
    return {"DATA_BASE": mes, "DOCUMENTO": documento, "CONTA": conta, "NOME_CONTA": f"Conta {conta}",
            "SALDO": saldo, "NOME_INSTITUICAO": "Banco A", "NOME_CONGL": "A - PRUDENCIAL"}


@pytest.fixture
def base(tmp_path, monkeypatch):
    caminho = tmp_path / "dados.parquet"

    def gravar(*linhas):
        pd.DataFrame(linhas).to_parquet(caminho, index=False)

    gravar(_linha("202411", ANTIGA), _linha("202412", ANTIGA), _linha("202412", ANTIGA, "4066"),
           _linha("202501", NOVA), _linha("202506", NOVA))
    cache = SimpleNamespace(arquivo_dados=caminho)
    pedidos, zips = [], {}

    def carregar(yyyymm, **_):
        pedidos.append(yyyymm)
        if yyyymm not in zips:
            raise OSError("fora do ar")
        return pd.DataFrame(zips[yyyymm])

    monkeypatch.setattr(app1, "get_cache_manager",
                        lambda: SimpleNamespace(base_dir=tmp_path, get_cache=lambda _: cache))
    monkeypatch.setattr(caches, "load_bloprudencial_df_cached", carregar)
    leitores = (app1._carregar_bloprud_conta_por_periodos, app1._catalogo_contas_bloprudencial)
    for leitor in leitores:
        leitor.clear()
    yield SimpleNamespace(cache=cache, gravar=gravar, pedidos=pedidos, zips=zips)
    for leitor in leitores:
        leitor.clear()


def test_conta_ausente_em_mes_ja_publicado_nao_abre_o_zip(base):
    df = app1._carregar_bloprud_conta_por_periodos(("202411", "202412", "202501", "202506"), conta_cosif=NOVA)
    assert df["DATA_BASE"].tolist() == ["202501", "202506"]
    assert base.pedidos == []


def test_mes_fora_do_parquet_continua_vindo_do_zip(base):
    base.zips["202507"] = [_linha("202507", NOVA, saldo=77.0)]
    df = app1._carregar_bloprud_conta_por_periodos(("202411", "202506", "202507"), conta_cosif=NOVA)
    assert dict(zip(df["DATA_BASE"], df["VALOR_CONTA"])) == {"202506": 10.0, "202507": 77.0}
    assert base.pedidos == ["202507"]


def test_documento_fora_do_parquet_continua_vindo_do_zip(base):
    # Junho/2025 tem 4060, mas o 4066 do semestre ainda não chegou à base.
    base.zips["202506"] = [_linha("202506", NOVA, "4066", 55.0)]
    df = app1._carregar_bloprud_conta_por_periodos(("202412", "202506"), conta_cosif=NOVA, documento_bloprudencial="4066")
    assert df["VALOR_CONTA"].tolist() == [55.0]
    assert base.pedidos == ["202506"]


def test_catalogo_4066_nao_procura_balanco_fora_de_junho_e_dezembro(base):
    assert app1._catalogo_contas_bloprudencial(("202411", "202501"), documento_bloprudencial="4066").empty
    assert base.pedidos == []
    base.zips["202506"] = [_linha("202506", NOVA, "4066")]
    catalogo = app1._catalogo_contas_bloprudencial(("202501", "202506"), documento_bloprudencial="4066")
    assert catalogo["CONTA"].tolist() == [NOVA] and base.pedidos == ["202506"]


def test_parquet_ilegivel_usa_os_zips(base):
    base.cache.arquivo_dados.write_bytes(b"corrompido")
    base.zips["202501"] = [_linha("202501", NOVA)]
    df = app1._carregar_bloprud_conta_por_periodos(("202412", "202501"), conta_cosif=NOVA)
    assert df["DATA_BASE"].tolist() == ["202501"] and base.pedidos == ["202412", "202501"]


def test_parquet_novo_atualiza_os_meses_cobertos(base):
    assert "202507" not in competencias_cobertas(base.cache, "4060")
    base.gravar(_linha("202506", NOVA), _linha("202507", NOVA))
    assert competencias_cobertas(base.cache, "4060") == {"202506", "202507"}


def test_pagina_html_do_bcb_nao_fica_guardada_como_zip(tmp_path, monkeypatch):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as pacote:
        pacote.writestr("202312BLOPRUDENCIAL.CSV", "x")
    respostas = [b"<html>erro</html>", buffer.getvalue()]
    monkeypatch.setattr(bloprudencial.requests, "get",
                        lambda *a, **k: SimpleNamespace(content=respostas.pop(0), raise_for_status=lambda: None))
    destino = tmp_path / "zips" / "202312BLOPRUDENCIAL.csv.zip"
    with pytest.raises(ValueError, match="202312"):
        bloprudencial.download_bloprudencial_zip("202312", tmp_path)
    assert not destino.exists()
    # Quem já tem a página salva como ZIP se recupera sozinho na próxima leitura.
    destino.write_bytes(b"<html>erro antigo</html>")
    assert zipfile.is_zipfile(bloprudencial.download_bloprudencial_zip("202312", tmp_path))
    assert respostas == []

"""O Explorador COSIF só abre o ZIP mensal do BCB quando ele pode completar a base."""
import io
import time
from types import SimpleNamespace
import zipfile

import pandas as pd
import pytest

import app1
import utils.ifdata_cache as caches
from utils.ifdata_cache import bloprudencial, cosif_zips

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
    versoes, consultas = {}, []

    def head(url, **_):
        mes = url.rsplit("/", 1)[1][:6]
        consultas.append(mes)
        etag = versoes.get(mes, "v1")
        if isinstance(etag, Exception):
            raise etag
        tipo = "application/x-zip-compressed" if etag else "text/html"
        return SimpleNamespace(status_code=200, headers={"Content-Type": tipo, "ETag": etag})

    def conferir(**so_no_zip):
        """Registra a versão v1 de cada mês como já comparada com a base."""
        return {mes: {"etag": "v1", "sha256": "", "base": cosif_zips.assinatura(pares),
                      "so_no_zip": so_no_zip.get("m" + mes, [])}
                for mes, pares in cosif_zips.pares_da_base(caminho).items()}

    conferidos = conferir()
    monkeypatch.setattr(cosif_zips.requests, "head", head)
    monkeypatch.setattr(cosif_zips, "_conferidos", lambda: conferidos)
    leitores = (app1._carregar_bloprud_conta_por_periodos, app1._catalogo_contas_bloprudencial)

    def limpar():
        cosif_zips._versoes.clear()
        cosif_zips._aprendidos.clear()
        for leitor in leitores:
            leitor.clear()

    limpar()
    yield SimpleNamespace(cache=cache, gravar=gravar, pedidos=pedidos, zips=zips, versoes=versoes, limpar=limpar,
                          consultas=consultas, conferir=lambda **k: conferidos.update(conferir(**k)))
    limpar()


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
    # Junho/2025 tem 4060; o BCB republicou o ZIP com o 4066 do semestre.
    base.versoes["202506"] = "v2"
    base.zips["202506"] = [_linha("202506", NOVA, "4066", 55.0)]
    df = app1._carregar_bloprud_conta_por_periodos(("202412", "202506"), conta_cosif=NOVA, documento_bloprudencial="4066")
    assert df["VALOR_CONTA"].tolist() == [55.0]
    assert base.pedidos == ["202506"]


def test_catalogo_4066_so_abre_o_zip_republicado(base):
    assert app1._catalogo_contas_bloprudencial(("202411", "202501"), documento_bloprudencial="4066").empty
    assert base.pedidos == []
    base.versoes["202506"] = "v2"
    base.zips["202506"] = [_linha("202506", NOVA, "4066")]
    catalogo = app1._catalogo_contas_bloprudencial(("202501", "202506"), documento_bloprudencial="4066")
    assert catalogo["CONTA"].tolist() == [NOVA] and base.pedidos == ["202506"]


def test_conta_que_so_existe_no_zip_republicado_continua_na_tela(base):
    base.conferir(m202501=[f"4060:{ANTIGA}"])
    base.zips["202501"] = [_linha("202501", ANTIGA, saldo=0.26)]
    df = app1._carregar_bloprud_conta_por_periodos(("202412", "202501", "202506"), conta_cosif=ANTIGA)
    assert dict(zip(df["DATA_BASE"], df["VALOR_CONTA"])) == {"202412": 10.0, "202501": 0.26}
    assert base.pedidos == ["202501"]


def test_versao_nova_no_bcb_leva_ao_zip(base):
    base.versoes["202411"] = "v2"
    base.zips["202411"] = [_linha("202411", NOVA, saldo=33.0)]
    df = app1._carregar_bloprud_conta_por_periodos(("202411", "202412", "202501"), conta_cosif=NOVA)
    assert dict(zip(df["DATA_BASE"], df["VALOR_CONTA"])) == {"202411": 33.0, "202501": 10.0}
    assert base.pedidos == ["202411"]


def test_base_diferente_da_conferida_nao_usa_a_conferencia(base):
    base.gravar(_linha("202411", ANTIGA), _linha("202411", "1300000003"), _linha("202501", NOVA))
    app1._carregar_bloprud_conta_por_periodos(("202411", "202501"), conta_cosif=NOVA)
    assert base.pedidos == ["202411"]


def test_consulta_ao_bcb_e_feita_uma_vez_por_mes(base):
    app1._carregar_bloprud_conta_por_periodos(("202411", "202412", "202501"), conta_cosif=NOVA)
    app1._carregar_bloprud_conta_por_periodos(("202411", "202501"), conta_cosif="1300000003")
    assert sorted(base.consultas) == ["202411", "202412", "202501"]


def test_bcb_fora_do_ar_mostra_a_base_sem_baixar(base, caplog):
    base.versoes.update({mes: OSError("fora do ar") for mes in ("202411", "202412")})
    df = app1._carregar_bloprud_conta_por_periodos(("202411", "202412", "202501"), conta_cosif=NOVA)
    assert df["DATA_BASE"].tolist() == ["202501"] and base.pedidos == []
    assert "202411, 202412" in caplog.text


def test_bcb_pendurado_respeita_o_prazo_total(base, monkeypatch):
    monkeypatch.setattr(cosif_zips, "PRAZO_CONSULTA", 0.2)
    monkeypatch.setattr(cosif_zips, "_consultar", lambda mes: time.sleep(2))
    inicio = time.perf_counter()
    assert set(cosif_zips.versoes_publicadas([f"2024{m:02d}" for m in range(1, 13)] * 2).values()) == {None}
    assert time.perf_counter() - inicio < 1


def test_html_no_lugar_do_zip_vale_a_ultima_conferencia(base):
    base.conferir(m202501=[f"4060:{ANTIGA}"])
    base.versoes.update({"202501": "", "202506": ""})
    base.zips["202501"] = [_linha("202501", ANTIGA, saldo=0.26)]
    app1._carregar_bloprud_conta_por_periodos(("202501", "202506"), conta_cosif=ANTIGA)
    assert base.pedidos == ["202501"]


def test_zip_em_disco_ja_lido_nao_e_relido(base, tmp_path):
    pasta = tmp_path / "data/cache/bcb_bloprudencial/zips"
    pasta.mkdir(parents=True)
    with zipfile.ZipFile(pasta / "202411BLOPRUDENCIAL.csv.zip", "w") as pacote:
        pacote.writestr("x.csv", "x")
    base.zips["202411"] = [_linha("202411", ANTIGA)]
    for conta in (NOVA, "1300000003"):
        app1._carregar_bloprud_conta_por_periodos(("202411",), conta_cosif=conta)
    assert base.pedidos == ["202411"] and base.consultas == []


def test_parquet_ilegivel_usa_os_zips(base):
    base.cache.arquivo_dados.write_bytes(b"corrompido")
    base.zips["202501"] = [_linha("202501", NOVA)]
    df = app1._carregar_bloprud_conta_por_periodos(("202412", "202501"), conta_cosif=NOVA)
    assert df["DATA_BASE"].tolist() == ["202501"] and base.pedidos == ["202412", "202501"]


def test_conferencia_versionada_so_lista_conta_ausente_da_base():
    base = cosif_zips.pares_da_base(app1.APP_DIR / "data/bundled/bloprudencial/dados.parquet")
    for mes, item in cosif_zips._conferidos().items():
        # Depois de uma atualização da base, o mês alterado volta a ser conferido no BCB até regerar o arquivo.
        if mes in base and item["base"] == cosif_zips.assinatura(base[mes]):
            assert not {tuple(par.split(":")) for par in item["so_no_zip"]} & base[mes]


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

"""Janelas recentes de taxas: só o que falta, validado, somado ao histórico na leitura."""
from pathlib import Path

import pandas as pd
import pytest

from utils.ifdata_cache import taxas_juros_historico as tj


def _bruto(inicio: str, fim: str, taxa: float, bancos=("11111111", "22222222")) -> pd.DataFrame:
    return pd.DataFrame([
        {"InicioPeriodo": inicio, "FimPeriodo": fim, "codigoSegmento": "1", "Segmento": "PESSOA FÍSICA",
         "codigoModalidade": "221101", "Modalidade": "Cartão", "Posicao": i + 1,
         "InstituicaoFinanceira": f"BANCO {cnpj}", "TaxaJurosAoMes": taxa, "TaxaJurosAoAno": taxa * 12,
         "cnpj8": cnpj}
        for i, cnpj in enumerate(bancos)
    ])


CALENDARIO = pd.DataFrame({
    "inicio_periodo": pd.to_datetime(["2026-09-01", "2026-09-02", "2026-09-03", "2026-09-04"]),
    "fim_periodo": pd.to_datetime(["2026-09-08", "2026-09-09", "2026-09-10", "2026-09-11"]),
    "tipo_modalidade": pd.array(["D"] * 4, dtype="string"),
    "ano_inicio": pd.array([2026] * 4, dtype="Int16"),
})
PARAMETROS = pd.DataFrame({"tipo_modalidade": ["D"], "codigo_segmento": ["1"], "segmento": ["PESSOA FÍSICA"],
                           "codigo_modalidade": ["221101"], "modalidade": ["Cartão"]}).astype("string")


@pytest.fixture
def cache(tmp_path: Path):
    cache = tj.TaxasJurosHistoricoCache(tmp_path)
    cache.cache_dir.mkdir(parents=True, exist_ok=True)
    # Histórico consolidado com as duas primeiras janelas.
    fatos = pd.concat([
        tj.normalize_taxas_juros_historico_frame(_bruto("2026-09-01", "2026-09-08", 5.0), run_id="base"),
        tj.normalize_taxas_juros_historico_frame(_bruto("2026-09-02", "2026-09-09", 5.1), run_id="base"),
    ], ignore_index=True)
    fatos.to_parquet(cache.arquivo_dados, index=False)
    CALENDARIO.iloc[:2].to_parquet(cache.dimension_paths()["datas"], index=False)
    PARAMETROS.to_parquet(cache.dimension_paths()["parametros"], index=False)
    return cache


@pytest.fixture
def bc(monkeypatch):
    pedidos = []

    def intervalo(inicio, **_):
        pedidos.append(inicio)
        return pd.concat([_bruto("2026-09-03", "2026-09-10", 5.2), _bruto("2026-09-04", "2026-09-11", 5.3)])

    monkeypatch.setattr(tj, "fetch_taxas_juros_datas_disponiveis", lambda **_: CALENDARIO.copy())
    monkeypatch.setattr(tj, "fetch_taxas_juros_parametros_consulta", lambda **_: PARAMETROS.copy())
    monkeypatch.setattr(tj, "fetch_taxas_juros_historico_intervalo", intervalo)
    return pedidos


def test_traz_so_as_janelas_posteriores_e_os_leitores_somam(cache, bc):
    assert tj.get_taxas_juros_historico_anchor_date(cache) == pd.Timestamp("2026-09-09")
    assert tj.versao_taxas_juros_recentes(cache) == ""

    resultado = tj.atualizar_taxas_juros_recentes(cache)

    assert bc == ["2026-09-03"]  # uma consulta por intervalo, a partir da primeira janela que falta
    assert resultado["janelas"] == 2 and resultado["linhas"] == 4
    assert resultado["ate"] == pd.Timestamp("2026-09-11")
    assert tj.get_taxas_juros_historico_anchor_date(cache) == pd.Timestamp("2026-09-11")
    assert tj.versao_taxas_juros_recentes(cache) != ""
    fatia = tj.load_taxas_juros_historico_slice(cache, codigo_segmento="1", codigo_modalidade="221101")
    assert sorted(fatia["inicio_periodo"].dt.strftime("%d").unique()) == ["01", "02", "03", "04"]
    mensal = tj.load_taxas_juros_historico_monthly_slice(
        cache, codigo_segmento="1", codigo_modalidade="221101", fim_periodo_min="2026-09-01")
    assert mensal["taxa_juros_ao_mes"].astype(float).round(2).unique().tolist() == [5.3]  # último ponto do mês vem do complemento


def test_complemento_e_ignorado_quando_o_historico_o_alcanca(cache, bc):
    tj.atualizar_taxas_juros_recentes(cache)
    # Nova publicação do histórico já cobre a janela de 03/09: o complemento deixa de valer.
    CALENDARIO.iloc[:3].to_parquet(cache.dimension_paths()["datas"], index=False)
    assert tj.get_taxas_juros_historico_anchor_date(cache) == pd.Timestamp("2026-09-10")
    assert tj._fontes_parquet(cache) == [str(cache.arquivo_dados)]


def test_janela_invalida_interrompe_a_sequencia_sem_buraco(cache, monkeypatch, bc):
    duplicada = pd.concat([_bruto("2026-09-03", "2026-09-10", 5.2)] * 2)  # duplicidade reprova a janela
    monkeypatch.setattr(tj, "fetch_taxas_juros_historico_intervalo",
                        lambda *_a, **_k: pd.concat([duplicada, _bruto("2026-09-04", "2026-09-11", 5.3)]))
    with pytest.raises(RuntimeError, match="Nenhuma janela nova"):
        tj.atualizar_taxas_juros_recentes(cache)
    assert tj.versao_taxas_juros_recentes(cache) == ""


def test_sem_janela_nova_nao_consulta_o_intervalo(cache, monkeypatch, bc):
    monkeypatch.setattr(tj, "fetch_taxas_juros_datas_disponiveis", lambda **_: CALENDARIO.iloc[:2].copy())
    assert tj.atualizar_taxas_juros_recentes(cache)["janelas"] == 0
    assert bc == []

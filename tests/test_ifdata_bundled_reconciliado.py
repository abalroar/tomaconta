"""Confere o parquet consumido pelo aplicativo com as referências da auditoria."""

import hashlib
import json
import shutil
from pathlib import Path

import pandas as pd
import pytest


BUNDLED = Path(__file__).resolve().parents[1] / "data" / "bundled"


def _registro(periodo, instituicao, colunas):
    dados = pd.read_parquet(
        BUNDLED / "critical_screens" / "dados.parquet",
        filters=[("Período", "=", periodo), ("Instituição", "=", instituicao)],
        columns=colunas,
    )
    assert len(dados) == 1
    return dados.iloc[0]


def test_curado_usa_pr_e_rwa_da_cred_morlan():
    coluna = "Índice de Basileia Total (%)"
    dados = pd.read_parquet(
        BUNDLED / "critical_screens" / "dados.parquet",
        filters=[("Período", "=", "2/2026")],
        columns=["Instituição", coluna],
    )
    morlan = dados[dados["Instituição"].str.endswith("CRED MORLAN")]
    assert morlan[coluna].item() == pytest.approx(8920599.59 / 7464553.46)


def test_vox_sem_junho_preserva_lucro_do_segundo_semestre_sem_imputar_anual():
    anual, semestre = "Lucro Líquido Acumulado YTD", "Trace::Lucro Líquido Semestral"
    row = _registro("4/2025", "VOX IP - PRUDENCIAL", [anual, semestre])
    assert pd.isna(row[anual])
    assert row[semestre] == pytest.approx(3665370.40, abs=.01)


def test_itau_sem_tvm_isolado_nao_publica_liquidez_parcial():
    coluna = "Ativos Líquidos"
    assert pd.isna(_registro("4/2024", "ITAU - PRUDENCIAL", [coluna])[coluna])
    assert pd.notna(_registro("1/2025", "ITAU - PRUDENCIAL", [coluna])[coluna])


@pytest.mark.parametrize("perimetro, instituicao, custo, receita", [
    ("derived_metrics", "ORIGINAL - PRUDENCIAL", -.0153142676, -.1499573593),
    ("derived_metrics_individual", "BANCO ORIGINAL S.A.", -.017951, -.153463),
])
def test_original_reversao_reduz_custos_em_cada_perimetro(perimetro, instituicao, custo, receita):
    carteira = "Custo de Crédito (%)"
    renda = "Custo de Crédito / Receita de Crédito (%)"
    dados = pd.read_parquet(
        BUNDLED / perimetro / "dados.parquet",
        filters=[("Período", "=", "2/2026"), ("Instituição", "=", instituicao)],
        columns=["Métrica", "Valor"],
    ).set_index("Métrica")["Valor"]
    assert dados[carteira] == pytest.approx(custo, abs=5e-7)
    assert dados[renda] == pytest.approx(receita, abs=5e-7)
    if perimetro == "derived_metrics":
        row = _registro("2/2026", instituicao, [carteira, renda])
        assert row[carteira] == pytest.approx(dados[carteira])
        assert row[renda] == pytest.approx(dados[renda])


@pytest.mark.parametrize("nome, instituicao", [
    ("principal", "ITAU - PRUDENCIAL"),
    ("principal_individual", "ITAÚ UNIBANCO S.A."),
])
def test_resumo_bundled_reconcilia_semestres_e_roe_com_bases_do_perimetro(nome, instituicao):
    df = pd.read_parquet(
        BUNDLED / nome / "dados.parquet",
        filters=[("Período", "in", ["4/2024", "2/2025", "4/2025"]), ("Instituição", "=", instituicao)],
        columns=["Período", "Lucro Líquido", "Lucro Líquido Acumulado YTD", "Patrimônio Líquido", "ROE Ac. YTD an. (%)"],
    ).set_index("Período")
    anual = df.at["2/2025", "Lucro Líquido"] + df.at["4/2025", "Lucro Líquido"]
    pl = df.at["4/2025", "Patrimônio Líquido"]
    if nome == "principal":
        pl = (pl + df.at["4/2024", "Patrimônio Líquido"]) / 2
    assert df.at["4/2025", "Lucro Líquido Acumulado YTD"] == pytest.approx(anual, abs=.01)
    assert df.at["4/2025", "ROE Ac. YTD an. (%)"] == pytest.approx(anual / pl)


@pytest.mark.parametrize("nome", [
    "capital", "principal", "principal_individual", "critical_screens",
    "derived_metrics", "derived_metrics_individual",
])
def test_digest_do_pacote_identifica_o_parquet_consumido(nome):
    pasta = BUNDLED / nome
    metadados = json.loads((pasta / "metadata.json").read_text(encoding="utf-8"))
    with (pasta / "dados.parquet").open("rb") as arquivo:
        assert hashlib.file_digest(arquivo, "sha256").hexdigest() == metadados["sha256"]


def test_manifesto_publica_os_mesmos_parquets_e_metadados_da_revisao_embarcada():
    manifesto = json.loads((BUNDLED.parent / "cache" / "manifest.json").read_bytes())
    revisao = manifesto["supplemental"]["bundled_corrections"]
    assert revisao["release_updated"] is True
    enviados = {item["name"]: item["sha256"] for item in manifesto["publication_assets"]}
    for nome in revisao["caches"]:
        info = manifesto["caches"][nome]
        # Publicações incrementais posteriores podem substituir parte do lote.
        if info.get("publication_id") != revisao["publication_id"]:
            continue
        for arquivo, chave in (("dados.parquet", "sha256"), ("metadata.json", "metadata_sha256")):
            asset = f"{nome}_{arquivo}"
            with (BUNDLED / nome / arquivo).open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            assert digest == info[chave] == manifesto["published_assets"][asset]["sha256"]
            if manifesto["publication_id"] == revisao["publication_id"]:
                assert enviados[asset] == digest


def test_pr_do_relatorio_5_independe_do_relatorio_1_na_mesma_competencia():
    # O Total e o RWA do Rel. 5 de mar/26 são da mesma edição da conta 79649.
    # O Resumo segue com seus valores próprios.
    nome = "MERCADO PAGO IP - PRUDENCIAL"
    pr = pd.read_parquet(
        BUNDLED / "capital" / "dados.parquet",
        filters=[("Período", "=", "1/2026"), ("CodInst", "=", "C0084820")],
        columns=["Patrimônio de Referência"],
    )["Patrimônio de Referência"].item()
    assert pr == pytest.approx(5721484501.78, abs=.01)
    trace = "Trace::Capital::Patrimônio de Referência"
    assert _registro("1/2026", nome, [trace])[trace] == pr


def test_runtime_atualiza_a_revisao_que_ainda_nao_tinha_pr_de_marco(tmp_path):
    from utils.ifdata_cache.critical_screens import CriticalScreensCache, load_critical_screens_slice

    cache = CriticalScreensCache(tmp_path)
    pasta = BUNDLED / "critical_screens"
    info = json.loads((pasta / "metadata.json").read_text(encoding="utf-8"))
    trace = "Trace::Capital::Patrimônio de Referência"
    banco = "MERCADO PAGO IP - PRUDENCIAL"
    anterior = pd.DataFrame({
        "Instituição": banco, "InstituiçãoKey": banco, "Período": info["periodos"], trace: float("nan"),
    })
    assert cache.salvar_local(
        anterior, info_extra={"schema_version": info["extra"]["schema_version"]},
        metadata_extra={"publication_id": "tomaconta-jun26-20261212-reconciliacao"},
    ).sucesso
    shutil.copytree(pasta, cache.bundled_dir, dirs_exist_ok=True)
    dados = load_critical_screens_slice(
        base_dir=tmp_path, instituicoes=[banco], periodos=["1/2026"], colunas=[trace],
    )
    assert dados[trace].item() == pytest.approx(5721484501.78, abs=.01)


def test_pl_de_abertura_da_listo_e_roe_da_avancard_seguem_o_codigo():
    pl = "Trace::PL Dez Ano Anterior"
    roe = "ROE Ac. YTD an. (%)"
    listo = _registro("2/2026", "LISTO SCD - PRUDENCIAL", [pl, roe])
    assert listo[pl] == pytest.approx(20037771.95, abs=.01)
    assert pd.isna(listo[roe])
    avancard = _registro("2/2026", "AVANCARD PROVER IP - PRUDENCIAL", [pl, roe])
    assert avancard[pl] == pytest.approx(165723406.87, abs=.01)
    assert avancard[roe] == pytest.approx(-.263072968434)


def test_3t26_recompoe_acumulado_por_codigo_sem_preencher_junho_ausente():
    ytd = "Lucro Líquido Acumulado YTD"
    apex = _registro("3/2026", "APEX GROUP DTVM - PRUDENCIAL", [ytd, "ROE Ac. Anualizado (%)"])
    assert apex[ytd] == pytest.approx(29_081_841.94, rel=0, abs=.01)
    assert apex["ROE Ac. Anualizado (%)"] == pytest.approx(.3652087)
    sem_junho = _registro("3/2026", "8B SERVICOS FINANCEIROS IP - PRUDENCIAL", [ytd])
    assert pd.isna(sem_junho[ytd])

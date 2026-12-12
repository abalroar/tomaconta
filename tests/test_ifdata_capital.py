"""Contratos dos índices divulgados nos relatórios 1 e 5 do IF.data."""

from pathlib import Path

import pandas as pd
import pytest

from utils.ifdata_cache import capital, extractor
from utils.ifdata_cache.critical_screens import build_critical_screens_dataframe


def _fonte(monkeypatch, linhas):
    cadastro = pd.DataFrame({"CodInst": ["00000007"], "NomeInstituicao": ["Banco de teste"]})
    valores = pd.DataFrame(linhas, columns=["Conta", "NomeColuna", "Saldo"])
    valores["CodInst"] = cadastro.at[0, "CodInst"]
    monkeypatch.setattr(extractor, "extrair_cadastro", lambda periodo: cadastro)
    monkeypatch.setattr(extractor, "extrair_valores", lambda *a, **kw: valores.copy())


@pytest.mark.parametrize("indice", [1.195061384, -1.05, 0.01270057, 0.0])
def test_preserva_razao_decimal_nos_dois_relatorios(monkeypatch, indice):
    _fonte(monkeypatch, [
        ("79664", "Índice de Basileia (n) = (e) / (j)", indice),
        ("79659", "Índice de Capital Principal (l) = (a) / (j)", indice),
    ])
    linha = extractor.extrair_capital("202606").iloc[0]
    assert linha["Índice de Basileia Capital"] == indice
    assert linha["Índice de Capital Principal"] == indice
    _fonte(monkeypatch, [("79664", "Índice de Basileia", indice)])
    assert extractor.extrair_resumo("202606").iloc[0]["Índice de Basileia"] == indice


def test_identifica_pr_e_rwa_pela_conta_no_relatorio_5(monkeypatch):
    _fonte(monkeypatch, [
        ("79649", "Patrimônio de Referência para Comparação com o RWA \n(e)", 106.0),
        ("79665", "Ativos Ponderados pelo Risco (RWA) (j)", 100.0),
        ("79645", "Capital Principal para Comparação com RWA (a)", 101.0),
    ])
    linha = extractor.extrair_capital("202606").iloc[0]
    assert linha["Patrimônio de Referência"] == 106
    assert linha["RWA Total"] == 100


def test_capital_aceita_layout_misto_e_preserva_complemento_ausente():
    dados = pd.DataFrame({
        "RWA Total": [100, None, None],
        "Ativos Ponderados pelo Risco (RWA) (i)": [None, 50, 100],
        "Patrimônio de Referência": [106, None, None],
        "Capital Principal": [101, 8, 11],
        "Capital Complementar": [None, 0, None],
        "Capital Nível II": [None, 1, None],
        "Índice de Basileia Capital": [None, None, 1.2],
    })
    resultado = capital.normalizar_capital(dados)
    assert resultado["Índice de Basileia Total (%)"].tolist() == pytest.approx([1.06, .18, 1.2])
    assert resultado["Índice de Capital Principal (CET1)"].tolist() == pytest.approx([1.01, .16, .11])
    assert resultado["Índice de Capital T1 (%)"].isna().tolist() == [True, False, True]


def test_base_curada_aceita_pr_ou_publicado_quando_falta_composicao(tmp_path):
    principal = pd.DataFrame({"Instituição": ["Banco A", "Banco B"], "Período": ["2/2026"] * 2})
    rel5 = principal.assign(**{
        "Patrimônio de Referência": [110, None],
        "RWA Total": [100, None],
        "Índice de Basileia Capital": [None, 1.2],
        "Índice de Capital Principal": [1.01, None],
    })
    base = build_critical_screens_dataframe(
        df_principal=principal, df_capital=rel5, df_ativo=None, df_passivo=None,
        df_dre=None, df_carteira_pf=None, df_carteira_pj=None,
        df_carteira_instrumentos=None, df_bloprudencial=None, base_dir=tmp_path,
    )
    assert base["Índice de Basileia Total (%)"].tolist() == pytest.approx([1.1, 1.2])
    assert base.iloc[0]["Trace::Capital::Patrimônio de Referência"] == 110
    assert base.iloc[0]["Índice de Capital Principal (CET1)"] == pytest.approx(1.01)


def test_capital_bundled_reconcilia_relatorios_em_junho_2026():
    pasta = Path(__file__).resolve().parents[1] / "data" / "bundled"
    casos = {"00731320": (8920599.59, 7464553.46), "C0088651": (62118937.86, 58967496.71)}
    for nome, coluna in [("capital", "Índice de Basileia Capital"), ("principal", "Índice de Basileia")]:
        campos = ["CodInst", coluna]
        if nome == "capital":
            campos += ["Patrimônio de Referência", "RWA Total", "Índice de Capital Principal"]
        dados = pd.read_parquet(
            pasta / nome / "dados.parquet", columns=campos,
            filters=[("Período", "=", "2/2026")],
        ).set_index("CodInst")
        for cod, (pr, rwa) in casos.items():
            assert dados.at[cod, coluna] == pytest.approx(pr / rwa)
            if nome == "capital":
                assert dados.at[cod, "Patrimônio de Referência"] == pytest.approx(pr)
                assert dados.at[cod, "RWA Total"] == pytest.approx(rwa)
        if nome == "capital":
            assert dados.at["C0088651", "Índice de Capital Principal"] == pytest.approx(62118937.86 / 58967496.71)

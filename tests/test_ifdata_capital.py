"""Contratos dos índices divulgados nos relatórios 1 e 5 do IF.data."""

import pandas as pd
import pytest

from utils.ifdata_cache import extractor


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

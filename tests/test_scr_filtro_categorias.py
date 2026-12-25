"""O filtro do SCR.data avalia cada categoria uma vez, com o mesmo resultado do filtro linha a linha."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from utils import scr_data_query as Q


@pytest.fixture()
def fato() -> pd.DataFrame:
    rng = np.random.default_rng(7)
    n = 400
    quadro = pd.DataFrame({
        "data_base": rng.choice(["2025-11", "2025-12", "2026-01", None], n),
        "uf": rng.choice(["SP", "RJ", "BA", None], n),
        "cliente": rng.choice(["PF", "PJ"], n),
        "modalidade_bcb": rng.choice(["PF - Cartão de crédito", "PJ - Capital de giro"], n),
        "carteira_ativa": rng.random(n),
    }, index=rng.permutation(n))
    return quadro.astype({c: "category" for c in ("data_base", "uf", "cliente", "modalidade_bcb")})


def _linha_a_linha(df, *, inicio=None, fim=None, **iguais):
    for coluna, alvo in iguais.items():
        df = df[df[coluna].astype(str).isin([alvo] if isinstance(alvo, str) else list(alvo))]
    if inicio is not None:
        df = df[df["data_base"].astype(str) >= inicio]
    if fim is not None:
        df = df[df["data_base"].astype(str) <= fim]
    return df


@pytest.mark.parametrize("texto", [False, True], ids=["categoria", "texto"])
@pytest.mark.parametrize("iguais, inicio, fim", [
    ({"cliente": "PF"}, None, None),
    ({"uf": ["SP", "RJ"]}, "2025-12", None),
    ({"uf": "nan"}, None, None),
    ({"uf": "ZZ"}, None, None),
    ({"cliente": "PJ", "modalidade_bcb": "PJ - Capital de giro"}, "2025-12", "2025-12"),
    # Sem data vira o texto "nan", que é maior que qualquer competência: entra no início e sai no fim.
    ({}, "2025-12", None),
    ({}, None, "2025-12"),
])
def test_mesmas_linhas_do_filtro_linha_a_linha(fato, texto, iguais, inicio, fim):
    if texto:
        fato = fato.astype({c: "object" for c in ("data_base", "uf", "cliente", "modalidade_bcb")})
    obtido = Q.filtrar(fato, data_base_inicial=inicio, data_base_final=fim, **iguais)
    pd.testing.assert_frame_equal(obtido, _linha_a_linha(fato, inicio=inicio, fim=fim, **iguais))


def test_categorias_numericas_e_quadro_vazio():
    quadro = pd.DataFrame({"segmento": pd.Categorical([1, 2, 1]), "valor": [1.0, 2.0, 3.0]})
    assert Q.filtrar(quadro, segmento=1)["valor"].tolist() == [1.0, 3.0]
    assert Q.filtrar(quadro.iloc[:0], segmento=1).empty


def test_nao_converte_todas_as_linhas_em_texto(fato, monkeypatch):
    tamanhos = []
    original = pd.Series.astype
    monkeypatch.setattr(pd.Series, "astype", lambda self, *a, **k: tamanhos.append(len(self)) or original(self, *a, **k))
    Q.filtrar(fato, cliente="PF", uf="SP", data_base_inicial="2025-12", data_base_final="2026-01")
    assert tamanhos == []

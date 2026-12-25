"""A foto do mês lê cada série uma vez, com os mesmos valores do cálculo série a série."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from utils import tabela_mensal_credito as T
from utils.sgs_credit_analytics import derive_credit_totals, to_wide


ARQUIVO = Path(__file__).resolve().parents[1] / "data" / "bundled" / "mercado_credito_sgs" / "dados.parquet"


@pytest.fixture(scope="module")
def historia() -> pd.DataFrame:
    return derive_credit_totals(to_wide(pd.read_parquet(ARQUIVO)))


def _serie_a_serie(historia: pd.DataFrame, mes: pd.Timestamp) -> dict[str, list[float | None]]:
    """Referência: refaz calendário e acumulado a cada célula, sem reaproveitar nada."""
    historia = historia.sort_index()
    saida = {}
    for i, linha in enumerate(T.LINHAS):
        valores = []
        for coluna in T.COLUNAS_FOTO:
            alias = linha.series.get(coluna.metrica)
            nomes = (alias,) if isinstance(alias, str) else alias
            if not nomes or any(nome not in historia for nome in nomes):
                valores.append(None)
                continue
            quadro = historia[list(nomes)].apply(pd.to_numeric, errors="coerce")
            serie = quadro.sum(axis=1, min_count=len(nomes)).where(quadro.notna().all(axis=1))
            if coluna.metrica in {"saldo", "concessoes"}:
                serie = serie / 1000.0
            serie = serie.reindex(pd.date_range(serie.index.min(), max(serie.index.max(), mes), freq="MS"))
            if coluna.calculo.startswith("acum"):
                serie = serie.rolling(12, min_periods=12).sum()
            valores.append(T._calcular(serie, coluna, mes))
        if linha.estilo != "secao" and any(v is not None for v in valores):
            saida[f"{i} {linha.rotulo}"] = valores
    return saida


def _foto(historia: pd.DataFrame, mes: pd.Timestamp) -> dict[str, list[float | None]]:
    posicao = {id(linha): i for i, linha in enumerate(T.LINHAS)}
    return {f"{posicao[id(linha)]} {linha.rotulo}": valores
            for linha, valores in T.montar_foto(historia, mes).linhas if linha.estilo != "secao"}


@pytest.mark.parametrize("mes", ["2026-10-01", "2025-01-01", "2012-03-01"])
def test_valores_iguais_aos_do_calculo_serie_a_serie(historia, mes):
    esperado = _serie_a_serie(historia, pd.Timestamp(mes))
    assert esperado and _foto(historia, pd.Timestamp(mes)) == esperado


def test_lacuna_ordem_e_mes_ainda_nao_publicado(historia):
    lacuna = historia.drop(pd.Timestamp("2026-03-01")).sample(frac=1, random_state=1)
    for mes in ("2026-10-01", "2026-12-01"):
        assert _foto(lacuna, pd.Timestamp(mes)) == _serie_a_serie(lacuna, pd.Timestamp(mes))
    assert _foto(historia[["ipca_mensal"]], pd.Timestamp("2026-10-01")) == {}


def test_dado_novo_aparece_e_a_historia_nao_muda(historia):
    antes, mes = historia.copy(), pd.Timestamp("2026-10-01")
    original = _foto(historia, mes)
    pd.testing.assert_frame_equal(historia, antes)
    revisada = historia.copy()
    revisada.loc[mes, "saldo_pf_total"] += 1000
    chave = next(k for k in original if k.endswith("Total PF"))
    assert _foto(revisada, mes)[chave][0] == pytest.approx(original[chave][0] + 1)


def test_calendario_e_montado_uma_vez(historia, monkeypatch):
    chamadas = []
    original = pd.date_range
    monkeypatch.setattr(T.pd, "date_range", lambda *a, **k: chamadas.append(a) or original(*a, **k))
    T.montar_foto(historia, pd.Timestamp("2026-10-01"))
    assert len(chamadas) == 1

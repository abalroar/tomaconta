"""A história completa viaja em ``attrs`` sem ser copiada.

O pandas faz deepcopy de ``attrs`` a cada operação derivada. Com a história
inteira ali, cada abertura de Estatísticas Crédito BC a copiava centenas de vezes.
"""

from __future__ import annotations

import gc
import weakref
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

import tabs.mercado_credito as MC
from utils.sgs_credit_analytics import derive_credit_totals, to_wide


ARQUIVO = Path(__file__).resolve().parents[1] / "data" / "bundled" / "mercado_credito_sgs" / "dados.parquet"
COM_HISTORIA = [chave for _, _, chave in MC.SECOES_DECK if chave]


@pytest.fixture(scope="module")
def dados() -> pd.DataFrame:
    bruto = pd.read_parquet(ARQUIVO)
    datas = pd.to_datetime(bruto["data"])
    return bruto.loc[datas >= datas.max() - pd.DateOffset(months=48)].copy()


@pytest.fixture()
def copias(monkeypatch) -> list[tuple[int, int]]:
    """Registra cada deepcopy que copia um DataFrame de verdade."""
    registro = []
    original = pd.DataFrame.__deepcopy__

    def contar(self, memo=None):
        registro.append(self.shape)
        return original(self, memo)

    monkeypatch.setattr(pd.DataFrame, "__deepcopy__", contar)
    return registro


def _janela(historia: pd.DataFrame) -> pd.DataFrame:
    fim = historia["saldo_pf_total"].last_valid_index()
    return MC._filter_period_range(historia, fim - pd.DateOffset(months=11), fim)


def test_operacoes_derivadas_levam_a_mesma_historia(dados, copias):
    historia = MC._HistoriaCompartilhada(derive_credit_totals(to_wide(dados)))
    janela = _janela(historia)
    ciclo = MC._janela_ciclo(janela, "Desde 2011")

    for derivada in (janela, janela.copy(), janela["inad_pf"], janela[["inad_pf"]] * 2, ciclo, ciclo.dropna(how="all")):
        assert derivada.attrs["full_history"] is historia
    assert copias == []


@pytest.mark.parametrize("chave", COM_HISTORIA)
def test_figuras_iguais_com_e_sem_compartilhar(dados, copias, chave):
    comum = derive_credit_totals(to_wide(dados))
    esperadas = [fig.to_json() for fig in MC._figuras_da_secao(chave, _janela(comum))]
    copias.clear()

    compartilhada = MC._HistoriaCompartilhada(comum.copy())
    obtidas = [fig.to_json() for fig in MC._figuras_da_secao(chave, _janela(compartilhada))]

    assert esperadas and obtidas == esperadas
    assert copias == []
    pd.testing.assert_frame_equal(pd.DataFrame(compartilhada), comum)  # nenhum leitor altera a história


def test_assinatura_do_arquivo_nao_muda_e_enxerga_revisao(dados):
    comum = derive_credit_totals(to_wide(dados))
    compartilhada = MC._HistoriaCompartilhada(comum.copy())
    assinatura = MC._assinatura_deck(_janela(comum), None)
    assert MC._assinatura_deck(_janela(compartilhada), None) == assinatura

    compartilhada.iloc[0, 0] = 123456.0  # fora da janela exibida
    assert MC._assinatura_deck(_janela(compartilhada), None) != assinatura


def test_copia_da_historia_e_independente(dados):
    historia = MC._HistoriaCompartilhada(derive_credit_totals(to_wide(dados)))
    copia = _janela(historia).attrs["full_history"].copy()
    copia["coluna_nova"] = 1.0
    copia.iloc[0, 0] = -1.0
    assert "coluna_nova" not in historia
    assert historia.iloc[0, 0] != -1.0


def test_historia_sai_da_memoria_sem_esperar_o_coletor():
    historia = MC._HistoriaCompartilhada(
        {"saldo_pf_total": [1.0, 2.0]}, index=pd.to_datetime(["2026-04-30", "2026-05-31"])
    )
    janela = _janela(historia)
    referencia = weakref.ref(historia)
    gc.disable()
    try:
        del historia, janela
        assert referencia() is None
    finally:
        gc.enable()


@pytest.mark.parametrize("area, extra", [
    ("Concessões", {}),
    ("Crédito SFN", {"sgs_credit_subsection": "Ciclo macro"}),
    ("Tabela Mensal", {}),
    ("Inadimplência e Provisionamento", {"sgs_npl_subsection": "Cobertura e Provisionamento"}),
])
def test_tela_nao_copia_a_historia(monkeypatch, dados, copias, area, extra):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setattr(MC, "_competencia_publicada_no_bcb", lambda: None)
    resultado = SimpleNamespace(sucesso=True, dados=dados, metadata={}, mensagem="")

    def tela(cache):
        from tabs.mercado_credito import render_mercado_credito

        render_mercado_credito(cache)

    app = AppTest.from_function(tela, kwargs={"cache": SimpleNamespace(carregar=lambda: resultado)})
    app.session_state["sgs_credit_main_section"] = area
    for chave, valor in extra.items():
        app.session_state[chave] = valor
    app.run(timeout=60)

    assert not app.exception
    assert len(app.main) > 5
    assert copias == []


def test_sem_sgs_a_historia_fica_vazia():
    vazia = MC._HistoriaCompartilhada(None)
    pd.testing.assert_frame_equal(pd.DataFrame(vazia), pd.DataFrame())
    assert MC._period_filter_silencioso(vazia).empty
    assert MC._competencias_por_fonte(vazia) == {}

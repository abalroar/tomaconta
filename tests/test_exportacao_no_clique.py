"""Estatísticas Crédito BC monta PPTX, Excel e CSV no clique, nunca ao desenhar a tela."""

from __future__ import annotations

from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import plotly.graph_objects as go
import pytest

import tabs.mercado_credito as MC
import utils.sgs_credit_pptx_export as EXPORT
import utils.tabela_mensal_credito as T
from utils.sgs_credit_analytics import derive_credit_totals, to_wide


ARQUIVO = Path(__file__).resolve().parents[1] / "data" / "bundled" / "mercado_credito_sgs" / "dados.parquet"


@pytest.fixture(scope="module")
def dados() -> pd.DataFrame:
    bruto = pd.read_parquet(ARQUIVO)
    datas = pd.to_datetime(bruto["data"])
    return bruto.loc[datas >= datas.max() - pd.DateOffset(months=30)].copy()


@pytest.fixture()
def botoes(monkeypatch) -> dict[str, dict]:
    registro: dict[str, dict] = {}
    monkeypatch.setattr(MC.st, "download_button", lambda rotulo, **kw: registro.update({kw["key"]: {"rotulo": rotulo, **kw}}))
    return registro


def _janela(dados: pd.DataFrame) -> pd.DataFrame:
    historia = derive_credit_totals(to_wide(dados))
    fim = historia["saldo_pf_total"].last_valid_index()
    return MC._filter_period_range(historia, fim - pd.DateOffset(months=11), fim)


def test_tabela_mensal_so_monta_arquivos_no_clique(dados, botoes, monkeypatch):
    chamadas = []
    excel, pptx = T.excel, T.pptx_foto
    monkeypatch.setattr(T, "excel", lambda *a: chamadas.append("excel") or excel(*a))
    monkeypatch.setattr(T, "pptx_foto", lambda *a: chamadas.append("pptx") or pptx(*a))

    MC._render_tabela_mensal(_janela(dados))

    assert chamadas == []
    assert set(botoes) == {"sgs_tabela_mensal_excel", "sgs_tabela_mensal_pptx"}
    assert all(botao["on_click"] == "ignore" for botao in botoes.values())
    assert botoes["sgs_tabela_mensal_excel"]["data"]()[:2] == b"PK"
    assert botoes["sgs_tabela_mensal_pptx"]["data"]()[:2] == b"PK"
    assert chamadas == ["excel", "pptx"]


def _pagina(monkeypatch, dados, figuras):
    monkeypatch.setattr(MC, "_render_concessoes", lambda wide: MC._EXPORT_FIGURES.get().extend(figuras))
    monkeypatch.setattr(MC, "_aviso_de_defasagem", lambda wide: None)
    monkeypatch.setattr(MC, "_botao_deck_completo", lambda *a, **k: None)
    monkeypatch.setattr(MC.st, "popover", lambda *a, **k: nullcontext())
    cache = SimpleNamespace(carregar=lambda: SimpleNamespace(sucesso=True, dados=dados, metadata={}, mensagem=""))
    MC.render_mercado_credito(cache)


def test_pptx_da_aba_leva_os_graficos_da_tela_e_nasce_no_clique(dados, botoes, monkeypatch):
    chamadas = []
    monkeypatch.setattr(EXPORT, "exportar_figuras_pptx",
                        lambda figuras, *, titulo_deck: chamadas.append((list(figuras), titulo_deck)) or (b"PK", {}))
    com_dados = [go.Figure(go.Scatter(x=["2026-01-01"], y=[i])) for i in range(2)]

    _pagina(monkeypatch, dados, [com_dados[0], go.Figure(), com_dados[1]])

    assert chamadas == []
    botao = botoes["sgs_pptx_Concessões_"]
    assert botao["rotulo"] == "Baixar 2 gráficos desta aba em PPTX"
    assert botao["on_click"] == "ignore"
    assert botao["data"]() == b"PK"
    [(figuras, titulo)] = chamadas
    assert [id(f) for f in figuras] == [id(f) for f in com_dados]
    assert titulo.endswith("· Concessões")


def test_falha_na_montagem_nao_derruba_a_tela(dados, botoes, monkeypatch):
    def falhar(*a, **k):
        raise RuntimeError("falha simulada")

    monkeypatch.setattr(EXPORT, "exportar_figuras_pptx", falhar)
    _pagina(monkeypatch, dados, [go.Figure(go.Scatter(x=["2026-01-01"], y=[1]))])

    with pytest.raises(RuntimeError, match="falha simulada"):
        botoes["sgs_pptx_Concessões_"]["data"]()


def test_nenhum_download_da_secao_recebe_arquivo_pronto():
    import ast

    for nome in ("mercado_credito.py", "scr_inadimplencia_view.py"):
        arvore = ast.parse((Path(MC.__file__).parent / nome).read_text(encoding="utf-8"))
        for no in ast.walk(arvore):
            if isinstance(no, ast.Call) and getattr(no.func, "attr", "") == "download_button":
                args = {k.arg: k.value for k in no.keywords}
                if getattr(args["key"], "value", None) == "sgs_deck_completo":
                    continue  # já é gerado por botão próprio e guardado na sessão
                assert isinstance(args["data"], ast.Lambda), f"{nome}:{no.lineno}"
                assert args["on_click"].value == "ignore", f"{nome}:{no.lineno}"

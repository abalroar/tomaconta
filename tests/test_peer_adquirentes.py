"""Peer de Adquirentes: fórmulas, trimestre a partir do acumulado semestral, identidades na base gravada e exportação."""
from __future__ import annotations

import io

import pandas as pd
import pytest

from utils.peer_adquirentes import config as C
from utils.peer_adquirentes import exportar, ifdata, vistas as V
from utils.peer_adquirentes.calculo import Coluna, Peer, avaliar, colunas_acumuladas, colunas_trimestrais
from utils.peer_adquirentes.mascara import MASCARA, POR_ID


def test_avaliar_propaga_ausente():
    assert avaliar("c1 + c2", {"c1": 1.0, "c2": 2.0}) == 3.0
    assert avaliar("c1 + c2", {"c1": 1.0}) is None
    assert avaliar("-(a + b) / c", {"a": 1.0, "b": 1.0, "c": 4.0}) == -0.5
    assert avaliar("a / b", {"a": 1.0, "b": 0.0}) is None


def test_mascara_referencias_validas():
    """Toda fórmula só usa contas (cNNN) ou ids de linhas anteriores."""
    import ast
    vistos = set()
    for it in MASCARA:
        for expr in (it.novo, it.antigo, it.num, it.den):
            if not expr:
                continue
            for n in ast.walk(ast.parse(expr, mode="eval")):
                if isinstance(n, ast.Name) and not n.id.startswith("c"):
                    assert n.id in POR_ID, (it.id, n.id)
                    if it.tipo != "razao":
                        assert n.id in vistos, f"{it.id} usa {n.id} antes de defini-lo"
        vistos.add(it.id)


def _visao_sintetica():
    """Lucro (c141870, leiaute novo) publicado acumulado no semestre: mar=10, jun=25, set=12, dez=30; PL=100 estável."""
    reg = []
    for p, ll in {"202503": 10, "202506": 25, "202509": 12, "202512": 30}.items():
        reg += [{"chave": "stone", "periodo": p, "conta": "141870", "valor": ll * 1e6},
                {"chave": "stone", "periodo": p, "conta": "140246", "valor": 100e6}]
    reg.append({"chave": "stone", "periodo": "202412", "conta": "78186", "valor": 100e6})
    return pd.DataFrame(reg)


def test_trimestre_e_acumulado_do_semestral():
    p = Peer(_visao_sintetica())
    lucro = POR_ID["lucro"]
    tri = {c.rotulo: p.valor("stone", lucro, c) for c in colunas_trimestrais("202512", "202503")}
    assert tri == {"1T25": 10, "2T25": 15, "3T25": 12, "4T25": 18}
    acum = {c.rotulo: p.valor("stone", lucro, c) for c in colunas_acumuladas("202512", 2025)}
    assert acum == {"dez/25": 55}
    assert p.valor("stone", lucro, Coluna("set/25", "202509", "acum")) == 37
    assert p.valor("stone", lucro, Coluna("jun/25", "202506", "acum")) == 25


def test_roe_anualizado_com_pl_medio():
    p = Peer(_visao_sintetica())
    roe = POR_ID["roe"]
    assert p.valor("stone", roe, Coluna("2T25", "202506", "tri")) == pytest.approx(15 * 4 / 100)
    assert p.valor("stone", roe, Coluna("jun/25", "202506", "acum")) == pytest.approx(25 * 2 / 100)   # PL de dez/24 no leiaute antigo


@pytest.fixture(scope="module")
def dados():
    if not C.BASE_CSV.exists():
        pytest.skip("base do peer não gerada")
    return V.Dados.carregar()


def test_base_tem_as_cinco_instituicoes(dados):
    assert set(dados.base["chave"]) == set(C.ORDEM)
    assert dados.ultimo >= "202606"


def test_identidades_fecham(dados):
    """Só a diferença conhecida da própria fonte (SumUp mar/26, Basileia informada × PR/RWA) pode aparecer."""
    pend = [c for c in dados.peer.conferencias() if c["status"] == "diferença"]
    assert all((c["chave"], c["periodo"], c["conferencia"].split(":")[0]) == ("sumup", "202603", "Basileia") for c in pend), pend


def test_numeros_ancora_jun26(dados):
    """Âncoras conferidas contra o IF.data em jun/26 (R$ milhões)."""
    col = Coluna("jun/26", "202606", "acum")
    v = lambda k, i: dados.peer.valor(k, POR_ID[i], col)
    assert v("stone", "lucro") == pytest.approx(2811.27, abs=0.01)
    assert v("stone", "lair") == pytest.approx(1535.31, abs=0.01)
    assert v("stone", "rwasp") == pytest.approx(11592.76, abs=0.01)
    assert v("mercadopago", "ativo") == pytest.approx(125042.64, abs=0.01)
    assert v("stone", "transacoes") == pytest.approx(5508.18, abs=0.01)
    # leiaute antigo: "–" onde não há equivalência
    assert dados.peer.valor("stone", POR_ID["transacoes"], Coluna("dez/24", "202412", "acum")) is None


def test_exportacoes_abrem(dados):
    from openpyxl import load_workbook
    from pptx import Presentation
    for v in (V.comparativo(dados), V.evolucao(dados), V.por_instituicao(dados, "cloudwalk")):
        wb = load_workbook(io.BytesIO(exportar.para_excel(v)))
        assert wb.sheetnames
        prs = Presentation(io.BytesIO(exportar.para_pptx(v)))
        assert len(prs.slides) >= 1


def test_normalizar_remove_duplicata_identica():
    linha = {"CodInst": "C0084686", "AnoMes": "202509", "NumeroRelatorio": "1", "Conta": "140220",
             "NomeColuna": "Ativo Total", "Saldo": 1.0}
    df, alertas = ifdata._normalizar([linha, dict(linha), dict(linha, Saldo=2.0)])
    assert len(df) == 1 and len(alertas) == 1


def test_baixar_cai_para_o_site_do_ifdata_quando_a_olinda_falha(monkeypatch):
    import pandas as pd
    import requests
    import utils.ifdata_cache.ifdata_web as web

    def falha(*a, **k):
        raise requests.ConnectionError("fora do ar")

    class Site:
        def valores(self, relatorio, tipo):
            assert (relatorio, tipo) == (1, 1)
            return pd.DataFrame([
                {"CodInst": "C0084710", "AnoMes": "202606", "NumeroRelatorio": "1", "Conta": "140220",
                 "NomeColuna": "Ativo Total", "Saldo": 10.0},
                {"CodInst": "C9999999", "AnoMes": "202606", "NumeroRelatorio": "1", "Conta": "140220",
                 "NomeColuna": "Ativo Total", "Saldo": 99.0},
            ])

    monkeypatch.setattr(requests, "get", falha)
    monkeypatch.setattr(web, "get_web_source", lambda periodo: Site())
    linhas = ifdata.baixar("202606", "1", ["C0084710"], tentativas=1)
    assert linhas == [{"CodInst": "C0084710", "AnoMes": "202606", "NumeroRelatorio": "1", "Conta": "140220",
                       "NomeColuna": "Ativo Total", "Saldo": 10.0}]
    # O site também cobre o leiaute antigo; lá a Olinda não traz agências (16) e postos (17), e o site deixa de trazer.
    class SiteAntigo:
        def valores(self, relatorio, tipo):
            return pd.DataFrame([
                {"CodInst": "C0084710", "AnoMes": "202412", "NumeroRelatorio": "1", "Conta": conta,
                 "NomeColuna": nome, "Saldo": 5.0}
                for conta, nome in (("78182", "Ativo Total"), ("16", "Número de Agências"))
            ])

    monkeypatch.setattr(web, "get_web_source", lambda periodo: SiteAntigo())
    linhas = ifdata.baixar("202412", "1", ["C0084710"], tentativas=1)
    assert [x["Conta"] for x in linhas] == ["78182"]


def test_criterio_do_peer_inclui_cielo_e_fiserv():
    assert {"cielo", "fiserv"} <= set(C.ORDEM)
    assert "conglomerado prudencial próprio" in C.CRITERIO


def test_capital_usa_o_relatorio_5_e_explica_a_diferenca_para_o_resumo():
    from openpyxl import load_workbook

    pr, rwa = 402_864_747.35, 1_526_744_734.30
    ib_resumo = 0.255096577755396
    b = pd.DataFrame([
        dict(chave="sumup", periodo="202603", relatorio=r, conta=c, valor=v, safra="2026-11-15")
        for r, c, v in [("1", "79649", pr), ("1", "79664", ib_resumo),
                        ("5", "79649", pr), ("5", "79664", pr / rwa), ("5", "79665", rwa)]
    ])
    for base in [b, b.iloc[::-1]]:
        d = V.Dados(base)
        assert d.peer.ponto("sumup", "202603")["basileia"] == pytest.approx(pr / rwa)
        pend = [c for c in d.peer.conferencias() if c["status"] == "diferença"]
        assert len(pend) == 1 and "Relatório 5" in pend[0]["conferencia"]
        assert pend[0]["diferenca"] == pytest.approx(pr / rwa - ib_resumo)
        vista = V.por_instituicao(d, "sumup", blocos=["g_capital"])
        assert "Relatório 5" in vista.nota
        xlsx = load_workbook(io.BytesIO(exportar.para_excel(vista)))
        linha = next(r for r in xlsx.active.values if r[0] == "Índice de Basileia")
        assert linha[-1] == pytest.approx(pr / rwa)
        grafico = V.evolucao(d, ["basileia"], ["sumup"]).graficos[0]
        assert grafico.series[0][1][-1] == pytest.approx(pr / rwa)
    parcial = b[~(b.relatorio.eq("5") & b.conta.eq("79664"))]
    assert V.Dados(parcial).peer.ponto("sumup", "202603")["basileia"] is None


def test_safra_preserva_indice_retirado_e_reapresentacoes_menores_que_meio_ponto(tmp_path, monkeypatch):
    import datetime as dt

    linha = {"CodInst": C.INSTITUICOES["sumup"]["cod"], "AnoMes": "202603", "NumeroRelatorio": "5",
             "Conta": "79664", "NomeColuna": "Índice de Basileia", "Saldo": .26}
    monkeypatch.setattr(C, "PASTA_DADOS", tmp_path)
    monkeypatch.setattr(C, "BASE_CSV", tmp_path / "base.csv")
    monkeypatch.setattr(C, "PRIMEIRO_PERIODO", "202603")
    monkeypatch.setattr(C, "RELATORIOS", ("5",))
    monkeypatch.setattr(ifdata, "baixar", lambda *a: [linha])
    for dia, valor, revisoes in [(1, .26, 0), (2, .261, 1), (3, None, 1), (4, None, 0)]:
        linha["Saldo"] = valor
        resultado = ifdata.atualizar(dt.date(2026, 5, dia), ate="202603")
        assert resultado["reapresentadas"] == revisoes
    base = ifdata.carregar_base()
    assert len(base) == 3
    assert ifdata.visao(base, "original").valor.iloc[0] == .26
    assert pd.isna(ifdata.visao(base).valor.iloc[0])
    assert pd.isna(ifdata.visao(base.iloc[1:].assign(safra=["2026-05-05", "2026-05-04"]), "original").valor.iloc[0])


def test_lacunas_em_adquirentes_ficam_indisponiveis_e_vazias_no_excel():
    from openpyxl import load_workbook

    linha = V.Linha("Basileia", [V.Cel(None, "pct1"), V.Cel(0, "pct1")])
    assert [V.texto(c) for c in linha.cels] == ["N/D", "0,0%"]
    vista = V.Vista("capital", "Capital", V.Tab("Taxa", ["1T26", "2T26"], [linha]))
    ws = load_workbook(io.BytesIO(exportar.para_excel(vista))).active
    assert ws["B4"].value is None
    assert ws["C4"].value == 0 and "%" in ws["C4"].number_format


def test_duplicatas_divergentes_na_mesma_safra_nao_decidem_por_ordem():
    linha = {"CodInst": C.INSTITUICOES["sumup"]["cod"], "AnoMes": "202603", "NumeroRelatorio": "5",
             "Conta": "79664", "NomeColuna": "Índice de Basileia", "Saldo": .26}
    for valores in [(.26, .261), (.261, .26), (.26, None)]:
        quadro, alertas = ifdata._normalizar([dict(linha, Saldo=v) for v in valores])
        assert len(quadro) == 1 and pd.isna(quadro.valor.iloc[0])
        assert alertas[0]["valores"] == list(valores)
    quadro, alertas = ifdata._normalizar([linha, linha])
    assert quadro.valor.tolist() == [.26] and not alertas

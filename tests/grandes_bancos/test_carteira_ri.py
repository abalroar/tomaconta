from io import BytesIO

import pytest
from openpyxl import load_workbook
from pptx import Presentation

from grandes_bancos.gdes import carteira, exportar, extrair, vistas


def test_bb_preserva_agregado_quando_falta_a_abertura_de_avais():
    dados = vistas.Dados(extrair.ler()).com(["bb"])
    bb = dados.idx["bb"]
    set25 = carteira.coluna(bb, "3T25")
    assert set25["cm_grandes"] == pytest.approx(270.223027 + 64.299131)
    assert set25["cm_avais"] is set25["cm_titulos"] is set25["cm_op_credito"] is None
    assert set25["pct_grandes"] == pytest.approx(334.522158 / 1278.644012)
    for tri in carteira.trimestres(dados.idx, "bb"):
        valores = carteira.coluna(bb, tri)
        assert valores["cm_total"] == pytest.approx(valores["cm_reportado"], abs=1e-6)
    set26 = carteira.coluna(bb, "3T26")
    assert set26["cm_grandes"] == pytest.approx(set26["cm_op_credito"] + set26["cm_titulos"])


def test_bb_variacao_da_carteira_na_vista_excel_e_slide():
    dados = vistas.Dados(extrair.ler()).com(["bb"])
    dados.idx["bb"] = {
        chave: {t: v for t, v in valores.items() if extrair.ordem(t) <= extrair.ordem("3T26")}
        for chave, valores in dados.idx["bb"].items()
    }
    vista = vistas.carteira_comparativo(dados)
    titulo = "Carteira Crédito Total (Consol.)"
    linha = next(l for l in vista.tabela.linhas if l.rotulo == titulo)
    assert linha.cels[1].v == pytest.approx(1306.664162 / 1278.644012 - 1)
    xlsx = load_workbook(BytesIO(exportar.para_excel(vista)), data_only=True)
    excel = next(r for r in xlsx["Tabela"].values if r[0] == titulo)
    assert excel[2] == pytest.approx(linha.cels[1].v)
    slides = Presentation(BytesIO(exportar.para_pptx(vista))).slides
    ppt = next(r for s in slides for shape in s.shapes if shape.has_table
               for r in shape.table.rows if r.cells[0].text == titulo)
    assert ppt.cells[2].text == "+2,2%"


def test_bb_ausencia_do_agregado_preserva_so_o_total_reportado():
    itens = {
        "cm_pf": {"1T26": 30}, "cm_mpme": {"1T26": 20},
        "cm_reportado": {"1T26": 100}, "cm_tvm_garantias": {"4T25": 12},
    }
    parcial = carteira.coluna(itens, "1T26")
    assert parcial["cm_total"] == 100
    assert parcial["cm_grandes"] is parcial["cm_total_brasil"] is parcial["dif_reportado"] is None
    assert parcial["pct_pf"] == .3
    assert carteira.coluna({"cm_pf": {"1T26": 0}}, "1T26")["pct_pf"] is None

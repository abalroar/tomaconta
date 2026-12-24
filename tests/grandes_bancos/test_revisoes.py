"""Quadro de números revisados: conta e exportação."""
import pytest

from grandes_bancos.gdes import exportar, extrair
from grandes_bancos.gdes import vistas as V


@pytest.fixture(scope="module")
def d():
    return V.Dados(extrair.ler())


def test_revisoes_partem_da_primeira_versao_e_do_numero_atual(d):
    v = V.revisoes(d.com(["bradesco"]))
    linha = next(l for l in v.tabela.linhas if l.rotulo == "Títulos Privados, 1T25")
    primeira, atual, dif, cresc, distorcido = (c.v for c in linha.cels)
    assert atual == pytest.approx(d.valor("bradesco", "1T25", "cm_titulos"))
    assert dif == pytest.approx(atual / primeira - 1)
    seguinte = d.valor("bradesco", "1T26", "cm_titulos")
    assert cresc == pytest.approx(seguinte / atual - 1) and distorcido == pytest.approx(seguinte / primeira - 1)


def test_revisoes_exportam(d):
    v = V.revisoes(d)
    assert exportar.para_excel(v)[:2] == b"PK" and exportar.para_pptx(v)[:2] == b"PK"


def test_tabela_longa_vira_mais_de_um_slide_sem_perder_linha(d):
    v = V.revisoes(d)
    paginas = exportar.paginar(v.tabela.linhas, v.linhas_por_slide)
    assert len(paginas) > 1 and all(len(p) <= v.linhas_por_slide for p in paginas)
    dados = lambda ls: [l.rotulo for l in ls if l.estilo not in ("grp", "sep")]
    assert dados([l for p in paginas for l in p]) == dados(v.tabela.linhas)
    assert all(p[0].estilo == "grp" for p in paginas)

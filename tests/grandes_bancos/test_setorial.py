"""Carteira PJ por setor (IF.data, Relatório 12) e quadro de números revisados."""
import pytest

from grandes_bancos.gdes import exportar, extrair, setorial
from grandes_bancos.gdes import vistas as V


@pytest.fixture(scope="module")
def d():
    return V.Dados(extrair.ler())


@pytest.fixture(scope="module")
def s():
    return setorial.Setor(setorial.ler())


def test_setores_somam_o_total_em_todos_os_trimestres():
    linhas = setorial.ler()
    assert linhas and setorial.conferir(linhas) == []


def test_serie_sem_buraco_e_cada_trimestre_no_seu_perimetro(s):
    fin, pru = s.trimestres(setorial.FINANCEIRO), s.trimestres(setorial.PRUDENCIAL)
    todos = fin + pru
    assert todos[0] == setorial.INICIO and pru[0] == setorial.CORTE
    assert all(setorial.deslocar(a, 1) == b for a, b in zip(todos, todos[1:]))


def _linha(cod, grupo, coluna, saldo):
    return {"CodInst": cod, "Grupo": grupo, "NomeColuna": coluna, "Saldo": saldo}


def test_leitura_mantem_ausencia_e_ignora_banco_sem_relatorio():
    itau = setorial.CODIGOS[setorial.PRUDENCIAL]["itau"]
    lido = setorial.interpretar([_linha(itau, "Construção", "Total", 2e9), _linha(itau, "Construção", setorial.VENCIDO, None),
                                 _linha(itau, None, "Total da Carteira de Pessoa Jurídica", 2e9)], "3T26")
    assert {l["banco"] for l in lido} == {"itau"}
    por = {l["setor"]: l for l in lido}
    assert por["construcao"]["saldo"] == 2000 and por["construcao"]["vencido"] is None and por["comercio"]["saldo"] is None
    assert setorial.conferir(lido) == []


def test_caixa_antiga_usa_o_cnpj_so_quando_falta_o_conglomerado():
    total = "Total da Carteira de Pessoa Jurídica"
    cnpj, cong = setorial.ALTERNATIVOS[setorial.FINANCEIRO]["cef"], setorial.CODIGOS[setorial.FINANCEIRO]["cef"]
    so_cnpj = setorial.interpretar([_linha(cnpj, None, total, 1e9)], "4T14")
    dois = setorial.interpretar([_linha(cnpj, None, total, 1e9), _linha(cong, None, total, 3e9)], "4T24")
    pega = lambda x: next(l["saldo"] for l in x if l["setor"] == "total")
    assert pega(so_cnpj) == 1000 and pega(dois) == 3000


def test_base_que_nao_fecha_nao_e_gravada(monkeypatch, tmp_path):
    itau = setorial.CODIGOS[setorial.PRUDENCIAL]["itau"]
    monkeypatch.setattr(setorial, "OUT", tmp_path)
    monkeypatch.setattr(setorial, "_consultar", lambda tri: [
        _linha(itau, "Construção", "Total", 1e9), _linha(itau, None, "Total da Carteira de Pessoa Jurídica", 5e9)] if tri == "3T26" else [])
    with pytest.raises(ValueError, match="não fecha"):
        setorial.atualizar()
    assert not (tmp_path / "setor_pj.csv").exists()


def test_vista_por_banco_nao_mistura_perimetros(d, s):
    for per in V.PERIMETROS:
        colunas = V.setor_banco(d, s, "itau", per).tabela.colunas
        assert colunas and {setorial.perimetro(t) for t in colunas} == {per}


def test_revisoes_partem_da_primeira_versao_e_do_numero_atual(d):
    v = V.revisoes(d.com(["bradesco"]))
    linha = next(l for l in v.tabela.linhas if l.rotulo == "Títulos Privados, 1T25")
    primeira, atual, dif, cresc, distorcido = (c.v for c in linha.cels)
    assert atual == pytest.approx(d.valor("bradesco", "1T25", "cm_titulos"))
    assert dif == pytest.approx(atual / primeira - 1)
    seguinte = d.valor("bradesco", "1T26", "cm_titulos")
    assert cresc == pytest.approx(seguinte / atual - 1) and distorcido == pytest.approx(seguinte / primeira - 1)


def test_vistas_novas_exportam(d, s):
    for v in (V.setor_comparativo(d, s), V.setor_banco(d, s, "bb"), V.revisoes(d)):
        assert exportar.para_excel(v)[:2] == b"PK" and exportar.para_pptx(v)[:2] == b"PK"


def test_tabela_longa_vira_mais_de_um_slide_sem_perder_linha(d):
    v = V.revisoes(d)
    paginas = exportar.paginar(v.tabela.linhas, v.linhas_por_slide)
    assert len(paginas) > 1 and all(len(p) <= v.linhas_por_slide for p in paginas)
    dados = lambda ls: [l.rotulo for l in ls if l.estilo not in ("grp", "sep")]
    assert dados([l for p in paginas for l in p]) == dados(v.tabela.linhas)
    assert all(p[0].estilo == "grp" for p in paginas)

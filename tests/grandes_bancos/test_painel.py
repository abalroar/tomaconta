"""Painel de crédito 2×2 (painel.py): confere com o slide de referência e testa a estrutura intermediária da vista."""
from pathlib import Path

import pytest
import yaml

from grandes_bancos.gdes import exportar, extrair, quadros
from grandes_bancos.gdes import painel as PN

FIXTURE = yaml.safe_load((Path(__file__).parent / "slide_painel.yaml").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def base():
    return extrair.ler()


@pytest.fixture(scope="module")
def slide(base):
    return PN.montar(base, list(quadros.GRANDES), "bradesco", FIXTURE["fim"], len(FIXTURE["periodos"]), "original")


def _divergencias(p: PN.Painel) -> set[tuple]:
    out = set()
    for chave, bancos in FIXTURE["valores"].items():
        k = 100 if PN.POR_CHAVE[chave].unidade == "%" else 1
        for b, esperados in bancos.items():
            obtidos = p.total(chave) if b == "total" else p.valores[chave].get(b)
            for i, e in enumerate(esperados):
                if e is None:
                    continue
                v = obtidos[i] if obtidos else None
                tol = 0.5 if isinstance(e, int) else 0.05          # rótulo inteiro ±0,5; com uma casa ±0,05
                if v is None or abs(v * k - e) > tol + 1e-9:
                    out.add((chave, b, p.tris[i]))
    return out


def test_janela_do_slide(slide):
    assert slide.tris == FIXTURE["periodos"]


def test_confere_com_o_slide(slide):
    """Só os pontos documentados divergem; o dado não é ajustado para bater."""
    documentadas = {(d["metrica"], d["banco"], t) for d in FIXTURE["divergencias"] for t in d["periodos"]}
    achadas = _divergencias(slide)
    assert achadas - documentadas == set(), f"divergências novas: {sorted(achadas - documentadas)}"
    assert documentadas - achadas == set(), f"passaram a bater (atualize a tabela): {sorted(documentadas - achadas)}"


def test_banco_em_foco_confere_em_todo_ponto(slide):
    for chave in ("npl90_pf", "npl90_mpme", "cc_pb", "cobertura_npl90"):
        assert not any(c == chave and b == "bradesco" for c, b, _ in _divergencias(slide)), chave


def test_ausencia_fica_none_e_nao_zero(base):
    p = PN.montar(base, ["bradesco", "bb", "cef"], "bradesco", "2T25", 12, "original")
    assert p.valores["renegociada"]["cef"] == [None] * 12          # Caixa não divulga renegociada
    assert "cef" in p.sem_dado("renegociada")
    bb_pme = p.valores["npl90_mpme"]["bb"]
    assert bb_pme[:-1] == [None] * 11 and bb_pme[-1] == pytest.approx(0.1057, abs=1e-4)   # frase do BB só a partir de 2T25
    assert all(t is not None for t in p.total("renegociada"))     # banco sem nenhum número fica fora do total
    t = PN.vista(p).tabela
    i = next(k for k, l in enumerate(t.linhas) if l.rotulo == PN.titulo_quadro(PN.POR_CHAVE["npl90_mpme"]))
    bb = next(l for l in t.linhas[i + 1:] if l.rotulo == quadros.NOMES["bb"])
    assert bb.cels[0].v is None and bb.cels[-1].v is not None and t.vazio == "N/D"   # a tela mostra N/D


def test_total_nao_completa_com_zero(base):
    p = PN.montar(base, ["bradesco", "bb"], "bradesco", "2T25", 12, "original")
    p.valores["renegociada"]["bb"][3] = None
    assert p.total("renegociada")[3] is None


def test_quebra_entre_4t24_e_1t25(slide, base):
    assert slide.tris[slide.quebra] == "1T25"
    assert slide.criterio(slide.quebra - 1) == PN.ROTULO_ANTES and slide.criterio(slide.quebra) == PN.ROTULO_DEPOIS
    v = PN.vista(slide)
    assert v.tabela.grupos == [(PN.ROTULO_ANTES, 10), (PN.ROTULO_DEPOIS, 2)]
    so_antes = PN.montar(base, ["bradesco"], "bradesco", "4T24", 8, "original")
    assert so_antes.quebra is None and so_antes.tris[-1] == "4T24"


def test_variacoes_em_pp_e_percentual(slide):
    i = slide.tris.index("2T25")
    tt, aa, cruza = slide.variacoes("npl90_pf", "bradesco", i)
    assert PN.fmt_delta(PN.POR_CHAVE["npl90_pf"], tt) == "+0,0 p.p."
    assert PN.fmt_delta(PN.POR_CHAVE["npl90_pf"], aa) == "−0,1 p.p."
    assert cruza                                                      # 2T24 → 2T25 atravessa a troca de critério
    tt, _, _ = slide.variacoes("renegociada", "bradesco", i)
    assert PN.fmt_delta(PN.POR_CHAVE["renegociada"], tt).endswith("%")


def test_modo_original_guarda_o_divulgado_na_epoca(base):
    orig = PN.montar(base, ["bb"], "bb", "2T25", 4, "original").valores["renegociada"]["bb"][-1]
    rev = PN.montar(base, ["bb"], "bb", "2T25", 4, "revisada").valores["renegociada"]["bb"][-1]
    assert round(orig) == 74 and rev > orig                           # o BB reapresentou o 2T25 depois


def test_escala_do_eixo():
    m = PN.POR_CHAVE["cobertura_npl90"]
    assert PN.escala(m, [1.6, 2.1]) == (1.5, 2.5, 0.25)              # cabe no eixo do slide
    lo, hi, d = PN.escala(m, [1.2, 2.6])
    assert lo == 1.0 and hi == 2.75 and d == 0.25                     # abre até caber, em múltiplos do passo


def test_metadados_centrais():
    for m in PN.METRICAS:
        assert m.unidade in ("R$ bi", "%") and m.delta in ("%", "p.p.") and m.definicao.endswith(".")
        assert m.delta == ("p.p." if m.unidade == "%" else "%")
        assert set(m.composicao) >= set(quadros.ORDEM_GRAFICO[:4]) or m.composicao


def test_exportacoes(slide):
    import io
    import zipfile

    from openpyxl import load_workbook

    x = exportar.painel_excel(slide)
    wb = load_workbook(io.BytesIO(x))
    assert wb.sheetnames[0] == "Painel" and len(wb.sheetnames) == 1 + len(PN.METRICAS)
    ws = wb["Carteira renegociada"]
    assert [c.value for c in ws[4]][1:13] == [t + ("*" if t == "1T25" else "") for t in FIXTURE["periodos"]]
    caixa = next(r for r in ws.iter_rows(min_row=5, values_only=True) if r[0] == quadros.NOMES["cef"])
    assert all(v is None for v in caixa[1:13])                       # sem dado = célula vazia
    assert len([n for n in zipfile.ZipFile(io.BytesIO(x)).namelist() if n.startswith("xl/charts/")]) == 5
    y = exportar.painel_pptx(slide)
    nomes = zipfile.ZipFile(io.BytesIO(y)).namelist()
    assert len([n for n in nomes if n.startswith("ppt/charts/chart")]) == 5
    assert len([n for n in nomes if n.startswith("ppt/slides/slide")]) == 1

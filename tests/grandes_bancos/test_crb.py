"""Seção Setores: leitura da tabela CRB do Pilar 3, contas e exportação."""
import io

import pytest

from grandes_bancos.gdes import crb, exportar_setor, slides_setor
from grandes_bancos.gdes import vistas_setor as W
from grandes_bancos.gdes.periodo import deslocar, ordem

CINCO = ["itau", "bradesco", "bb", "santander", "btg"]
DOIS = ["itau", "bradesco"]


@pytest.fixture(scope="module")
def S():
    return crb.Setores(crb.ler(), crb.ler_base_perimetro(), crb.ler_arquivos())


# ---------------------------------------------------------------- base
def test_setores_somam_o_total_em_todos_os_trimestres():
    linhas = crb.ler()
    assert linhas and crb.conferir(linhas) == []


def test_todo_nome_da_base_esta_no_depara_e_sem_repeticao():
    linhas = crb.ler()
    assert not [l for l in linhas if l["origem"] != crb.TOTAL and crb.setor_de(l["banco"], l["origem"], l["setor"]) is None]
    chaves = [(l["banco"], l["tri"], l["origem"], l["setor"]) for l in linhas]
    assert len(chaves) == len(set(chaves))


def test_series_sem_buraco(S):
    for b in CINCO:
        passo, ts = (1 if crb.frequencia(b) == "trimestre" else 4), S.tris(b)
        assert all(deslocar(x, passo) == y for x, y in zip(ts, ts[1:])), b
    assert S.tris("btg")[0] == "4T24" and S.tris("itau")[0] == "4T20"


def test_total_da_crb_bate_com_a_cr1(S):
    """As duas tabelas saem do mesmo relatório. Exceções conhecidas: BB até 2022 e Santander de 2022 a 2024."""
    fora = {(b, t) for (b, t, item), v in S.perimetro.items() if item == "total" and (x := S.exposicao(b, t, crb.TOTAL)) and abs(x / v - 1) > .005}
    assert fora <= {("bb", "4T20"), ("bb", "4T21"), ("bb", "4T22"), ("santander", "4T20"), ("santander", "4T21"), ("santander", "4T22"), ("santander", "4T24")}


def test_problematicos_batem_com_a_cr1(S):
    """Itaú, Bradesco e BTG em todas as datas; BB e Santander têm diferenças que os próprios relatórios trazem."""
    for b in ("itau", "bradesco", "btg"):
        for t in S.tris(b):
            crb_, cr1 = S.problematicos(b, t, crb.TOTAL), S.perimetro.get((b, t, "problematicos"))
            if crb_ is not None and cr1 is not None:
                assert crb_ == pytest.approx(cr1, rel=.005), (b, t)


def test_trimestre_em_que_a_planilha_do_itau_nao_fecha_com_a_cr1_fica_com_o_pdf(S):
    total = {"banco": "itau", "tri": "2T25", "origem": crb.TOTAL, "setor": "Total", "exposicao": 2381440.0, "problematicos": 62203.0}
    cr1 = [{"tri": "2T25", "item": "total", "valor": 2381440.0}, {"tri": "2T25", "item": "problematicos", "valor": 62738.0}]
    assert crb._difere_da_cr1([total], cr1) == {"2T25"}
    assert crb._difere_da_cr1([dict(total, problematicos=62738.0)], cr1) == set()
    assert not S.arquivos["itau", "2T25"]["titulo"].startswith(crb.PLANILHA)
    assert S.arquivos["itau", "3T25"]["titulo"].startswith(crb.PLANILHA)
    servicos = next(p for s, n, o, x, p in S.originais["itau", "2T25"] if n == "SERVIÇOS - DIVERSOS")
    assert servicos == pytest.approx(8.901)


def test_partes_da_cr1_somam_o_total(S):
    for b in CINCO:
        t = S.tris(b)[-1]
        assert sum(S.perimetro[b, t, k] for k in crb.DENTRO) == pytest.approx(S.perimetro[b, t, "total"], rel=.005)


def test_numeros_conferidos_no_relatorio(S):
    """Lidos à mão nos relatórios de dez/25 e set/26 (R$ bi)."""
    assert S.exposicao("itau", "3T26", crb.TOTAL) == pytest.approx(2640.423, abs=.01)
    assert S.exposicao("bb", "4T25", "energia") == pytest.approx(26.424, abs=.001)
    assert S.exposicao("bb", "4T25", crb.TOTAL) == pytest.approx(2133.179, abs=.001)
    assert S.problematicos("bb", "4T25", "telecom") == pytest.approx(.273, abs=.03)
    assert S.exposicao("santander", "4T25", "energia") == pytest.approx(24.6, abs=.1)
    assert S.soma("exposicao", CINCO, "4T25", crb.CORP) == pytest.approx(2194.4, abs=.1)
    assert S.indice(CINCO, "4T25", crb.CORP) == pytest.approx(.0427, abs=.0005)


# ---------------------------------------------------------------- leitura
def _itau(extra=()):
    return ["Exposiçõesporsetoreconômico", "PessoaJurídica 300 310 PessoaJurídica 20 5 1", "SetorPúblico 100 100 SetorPúblico - - -",
            "ENERGIA 40 40 ENERGIA - - -", "DIVERSOS 60 60 DIVERSOS - - -", "SetorPrivado 200 210 SetorPrivado 20 5 1",
            "PETROQUÍMICAEQUÍMICA 50 52 PETROQUÍMICAEQUÍMICA 4 1 (2)", "DIVERSOS 150 158 DIVERSOS 16 4 1", *extra,
            "PessoaFísica 700 740 PessoaFísica 30 9 8", "TotalGeral 1.000 1.050 TotalGeral 50 14 9"]


def test_pdf_do_itau_separa_setor_publico_e_aceita_nome_colado():
    por = {(l["origem"], l["setor"]): (l["exposicao"], l["problematicos"]) for l in crb.ler_itau_texto(_itau(), "4T26")}
    assert por["publico", "ENERGIA"] == (40, 0) and por["publico", "DIVERSOS"] == (60, 0) and por["", "DIVERSOS"] == (150, 16)
    assert por["", "PETROQUÍMICA & QUÍMICA"] == (50, 4) and por[crb.TOTAL, "Total"] == (1000, 50)


def test_setor_desconhecido_barra_o_arquivo():
    with pytest.raises(ValueError, match="fora do de-para.*SETOR NOVO"):
        crb.ler_itau_texto(_itau(["SETOR NOVO 10 10 SETOR NOVO 1 - -"]), "4T26")


def test_arquivo_que_nao_fecha_nao_entra(monkeypatch):
    linhas = crb.ler_itau_texto(_itau(), "4T26")
    linhas[0]["exposicao"] += 100
    monkeypatch.setitem(crb.LEITORES, "itau", lambda arq, tri: linhas)
    with pytest.raises(ValueError, match="setores somam"):
        crb.ler_documento(None, "itau", "4T26")


@pytest.mark.parametrize("titulo,tri", [("Gerenciamento de riscos e capital - Pilar 3  - 3T26", "3T26"), ("Tabelas Gerenciamento de Riscos - PILAR III - 4T25", "4T25"),
                                        ("Gerenciamento de Risco (Planilha Auxiliar) - Dezembro de 2025", "4T25"), ("Plano de Recuperação - Revisão 2024", None)])
def test_trimestre_sai_do_titulo(titulo, tri):
    assert crb.tri_do_titulo(titulo) == tri


def test_atualizar_busca_so_o_que_falta_e_falha_nao_apaga_a_base(monkeypatch, tmp_path):
    monkeypatch.setattr(crb, "OUT", tmp_path)
    monkeypatch.setattr(crb, "_devidos", lambda b: {"4T25", "1T26"})
    pedidos = []

    def ler(arq, banco, tri):
        pedidos.append(tri)
        if tri == "1T26":
            raise ValueError("leiaute novo")
        return [{"banco": banco, "tri": tri, "origem": "", "setor": "ENERGIA & SANEAMENTO", "exposicao": 10.0, "problematicos": None},
                {"banco": banco, "tri": tri, "origem": crb.TOTAL, "setor": "Total", "exposicao": 10.0, "problematicos": None}], []

    monkeypatch.setattr(crb, "listar", lambda b, ano: [{"banco": b, "tri": t, "titulo": t, "data": "", "url": ""} for t in ("4T25", "1T26")])
    monkeypatch.setattr(crb, "_baixar", lambda doc, pasta: None)
    monkeypatch.setattr(crb, "ler_documento", ler)
    entraram, avisos = crb.atualizar(so=["itau"])
    assert entraram == ["itau 4T25"] and "leiaute novo" in avisos[0]
    assert crb.ler()[0]["problematicos"] is None                          # ausência não vira zero
    pedidos.clear()
    assert crb.atualizar(so=["itau"])[0] == [] and pedidos == ["1T26"]


# ---------------------------------------------------------------- contas
def test_problematicos_antes_de_2022_sao_nd(S):
    assert S.problematicos("itau", "4T21", crb.CORP) is None and S.problematicos("itau", "1T22", crb.CORP) is not None


def test_variacao_nao_atravessa_a_nova_lista_do_bradesco(S):
    assert S.comparaveis(CINCO, "4T25") == ["itau", "bb", "santander", "btg"]
    assert S.var12(["bradesco"], "4T25", "varejo") is None
    assert S.var12(["bradesco"], "4T25", crb.TOTAL) is not None           # o total não depende da lista
    assert S.var12(["bradesco"], "3T26", "varejo") is not None


def test_aviso_aparece_so_na_janela_que_ele_afeta():
    def tem(b, de, ate, trecho, setores=None):
        return any(trecho in x for x in W._alertas([b], de, ate, setores))
    assert tem("itau", "4T24", "4T25", "Serviços Diversos") and tem("itau", "3T25", "3T26", "Serviços Diversos")
    assert not tem("itau", "4T25", "4T26", "Serviços Diversos") and not tem("itau", "4T24", "4T25", "Serviços Diversos", ["energia"])
    assert tem("santander", "4T24", "4T25", "R$ 71 bi") and not tem("santander", "4T25", "4T26", "R$ 71 bi")


def test_familias_cobrem_os_14_setores_uma_vez(S):
    ks = [k for f in S.familias for k in S.da_familia[f]]
    assert sorted(ks) == sorted(S.setores) and len(S.setores) == 14
    assert sum(S.soma("exposicao", CINCO, "4T25", v) for v in S.da_familia.values()) == pytest.approx(S.soma("exposicao", CINCO, "4T25", crb.CORP))


def test_evolucao_deixa_fora_o_banco_de_serie_curta_e_avisa(S):
    q = W.evolucao(S, CINCO, "dezembro")[0]
    assert "ex-BTG" in q.titulo and q.cats[0] == "dez/20" and "BTG" in q.nota
    assert "ex-" not in W.evolucao(S, DOIS, "trimestre")[0].titulo


def test_corporativo_mais_o_resto_fecha_com_o_total_na_tabela(S):
    por = {l.rotulo: l.cels[0].v for l in W.panorama(S, CINCO, "dezembro").tabela.linhas if l.cels}
    assert por["Carteira corporativa"] + sum(por[S.nomes[k]] for k in S.outros) == pytest.approx(por["Total da CRB"], rel=.001)


def test_setor_que_o_banco_nao_separa_e_nd_e_nao_zero(S):
    v = W.mapa(S, CINCO, "dezembro")
    saude = next(l for l in v.tabela.linhas if l.rotulo == "Saúde e farma")
    assert saude.cels[CINCO.index("bb")].v is None and any("Saúde e farma" in a for a in v.avisos)


# ---------------------------------------------------------------- comparativo entre bancos
@pytest.mark.parametrize("bs,freq,colunas", [(CINCO, "dezembro", 4), (DOIS, "trimestre", 5)])
def test_comparativo_traz_o_dado_de_cada_banco_na_coluna_dele(S, bs, freq, colunas):
    t = W.comparativo(S, bs, freq).tabela
    tri = S.comuns(bs, freq)[-1]
    assert t.bancos == bs and [n for _, n in t.grupos] == [colunas] * len(bs) and len(t.colunas) == colunas * len(bs)
    por = {l.rotulo: l.cels for l in t.linhas if l.cels}
    for k in [crb.CORP, *S.setores, crb.TOTAL]:
        cels = por[S.nomes[k]]
        assert len(cels) == len(t.colunas)
        for i, b in enumerate(bs):
            c = dict(zip(t.colunas[:colunas], (x.v for x in cels[i * colunas:(i + 1) * colunas])))
            x, p, ant = S.exposicao(b, tri, k), S.problematicos(b, tri, k), S.exposicao(b, crb.deslocar(tri, -4), k)
            assert c[t.colunas[0]] == x and c["Probl."] == (None if x is None or p is None else pytest.approx(p / x))
            if c["YoY"] is not None:
                assert c["YoY"] == pytest.approx(x / ant - 1)
            if c.get("QoQ") is not None:
                assert c["QoQ"] == pytest.approx(x / S.exposicao(b, crb.deslocar(tri, -1), k) - 1)


def test_comparativo_nao_calcula_variacao_por_cima_da_troca_de_lista(S):
    t = W.comparativo(S, CINCO, "dezembro").tabela
    i = CINCO.index("bradesco") * 4
    por = {l.rotulo: l.cels for l in t.linhas if l.cels}
    assert all(por[S.nomes[k]][i + 1].v is None and por[S.nomes[k]][i + 3].v is None for k in S.setores)
    assert por[S.nomes[crb.TOTAL]][i + 1].v is not None                     # o total não depende da lista de setores
    assert S.variacao(["bradesco"], "3T25", "energia", 1) is None and S.variacao(["bradesco"], "4T25", "energia", 1) is not None


def test_pesos_do_comparativo_somam_100_por_cento(S):
    t = W.comparativo(S, CINCO, "dezembro").tabela
    pesos = [l.cels for l in t.linhas if l.rotulo.startswith("% ")]
    for i in range(len(CINCO)):
        assert sum(c[i * 4].v or 0 for c in pesos) == pytest.approx(1, abs=.005)


def test_slides_do_comparativo_levam_todos_os_numeros_da_tela(S):
    """Com muitos bancos a tabela sai em dois temas (exposição e problemáticos): juntos, eles têm de trazer tudo."""
    from collections import Counter

    from pptx import Presentation
    from grandes_bancos.gdes.vistas import texto
    for bs, freq, colunas in ((CINCO, "dezembro", 10), (DOIS, "trimestre", 10), (["bb", "btg", "itau", "santander"], "dezembro", 8)):
        p = W.comparativo(S, bs, freq)
        tabs = [f.table for s in Presentation(io.BytesIO(slides_setor.pptx(p))).slides for f in s.shapes if f.has_table]
        assert all(len(t.columns) == colunas + 1 for t in tabs)
        slide = Counter(c.text for t in tabs for r in list(t.rows)[2:] for c in list(r.cells)[1:] if c.text)
        assert slide == Counter(x for l in p.tabela.linhas for c in l.cels if (x := texto(c, "N/D")))


def test_pontos_percentuais_iguais_na_tela_e_no_excel():
    from grandes_bancos.gdes.exportar import FMT_XL
    from grandes_bancos.gdes.vistas import Cel, texto
    assert [texto(Cel(v, "pp")) for v in (.31, -.31, .04, -.04, None)] == ["+0,3", "−0,3", "0,0", "0,0", ""]
    assert FMT_XL["pp"] == "[>=0.05]+0.0;[<=-0.05]-0.0;0.0"


# ---------------------------------------------------------------- perímetro
def test_perimetro_responde_as_perguntas_do_escopo():
    entra = {x["item"]: x["entra"] for x in crb.cfg()["escopo"]}
    assert entra["Limites de crédito não usados"] == "parte"              # só os que o banco não pode cancelar
    assert entra["FIDC, CRI e CRA de classe única"] == entra["FIDC, CRI e CRA com mais de uma classe"] == "nao"
    assert entra["Avais, fianças e outras garantias prestadas"] == entra["Debêntures, bonds e notas comerciais"] == "sim"
    assert all(x["base"] and x["regra"] for x in crb.cfg()["escopo"])


# ---------------------------------------------------------------- exportação
def _paginas(S):
    return [W.comparativo(S, CINCO, "dezembro"), W.comparativo(S, DOIS, "trimestre"),
            W.panorama(S, CINCO, "dezembro"), W.panorama(S, DOIS, "trimestre", True), W.setor_a_setor(S, CINCO, "dezembro"),
            W.por_setor(S, CINCO, "dezembro", "telecom"), W.mapa(S, CINCO, "dezembro", "indice"), W.por_banco(S, "itau"), W.o_que_entra(S, CINCO, "dezembro")]


def test_exportacao_leva_os_mesmos_numeros_da_tela(S):
    from openpyxl import load_workbook
    from pptx import Presentation

    for p in _paginas(S):
        xl = load_workbook(io.BytesIO(exportar_setor.excel(p)))
        assert len(xl["Gráficos"]._charts if p.quadros else []) == len(p.quadros), p.chave
        nums = [c.value for l in xl["Tabela"].iter_rows() for c in l if isinstance(c.value, (int, float))]
        assert nums == pytest.approx([c.v for l in p.tabela.linhas for c in l.cels if c is not None and isinstance(c.v, (int, float))]), p.chave
        graf = [f.chart for s in Presentation(io.BytesIO(slides_setor.pptx(p))).slides for f in s.shapes if f.has_chart]
        assert len(graf) == len(p.quadros), p.chave
        for g, q in zip(graf, p.quadros):                                     # cada número sob a data dele, inclusive com datas vazias
            datas = [str(c).split("\n")[0].rstrip("*") for c in g.plots[0].categories]
            for s, dado in zip(g.plots[0].series, q.series):
                tela = {c: v for c, v in zip(q.cats, dado.vals) if v is not None}
                assert {c: v for c, v in zip(datas, s.values) if v is not None} == pytest.approx(tela), (p.chave, q.titulo)


def test_tabelas_extras_saem_nos_dois_formatos(S):
    from openpyxl import load_workbook
    from pptx import Presentation

    p, extras = W.o_que_entra(S, CINCO, "dezembro"), W.extras(S, CINCO, "dezembro")
    assert {"Composição em R$", "De-para dos setores"} <= set(load_workbook(io.BytesIO(exportar_setor.excel(p, extras))).sheetnames)
    sem, com = (len(Presentation(io.BytesIO(slides_setor.pptx(p, e))).slides) for e in ([], extras))
    assert com > sem


def _recortes(S):
    for bs, freq in ((CINCO, "dezembro"), (DOIS, "trimestre"), (["btg"], "dezembro"), (["bb", "btg"], "dezembro")):
        yield W.comparativo(S, bs, freq), ()
        yield W.panorama(S, bs, freq), ()
        yield W.setor_a_setor(S, bs, freq), ()
        yield from ((W.por_setor(S, bs, freq, k), ()) for k in S.setores)
        yield from ((W.mapa(S, bs, freq, m), ()) for m in W.METRICAS)
        yield W.o_que_entra(S, bs, freq), W.extras(S, bs, freq)
    yield from ((W.por_banco(S, b), ()) for b in CINCO)


def test_slides_seguem_o_padrao_em_todos_os_recortes(S):
    """Título em uma linha, nada abaixo de 9 pt, nada sobre a linha de fontes e tabela que cabe também na prévia do macOS."""
    from pptx import Presentation

    pol = 914400
    for p, extras in _recortes(S):
        for n, s in enumerate(Presentation(io.BytesIO(slides_setor.pptx(p, extras))).slides, 1):
            onde = f"{p.titulo}, slide {n}"
            titulo = s.shapes[0].text_frame.text
            assert titulo and len(titulo) <= 100 and "N/D" not in titulo, f"{onde}: {titulo}"
            for f in s.shapes:
                assert f.left >= 0 and (f.left + f.width) / pol <= slides_setor.W and (f.top + f.height) / pol <= 6.9, onde
                celulas = [c.text_frame for l in f.table.rows for c in l.cells] if f.has_table else [f.text_frame] if f.has_text_frame else []
                assert all(r.font.size.pt >= 9 and r.font.name.startswith("Itau Display Pro") for t in celulas for q in t.paragraphs for r in q.runs if r.text), onde
                if f.has_table:
                    assert (f.top + f.height) / pol <= slides_setor.Y1 + .02 and len(f.table.rows) <= slides_setor.LINHAS + 2, onde


def test_eixo_nao_repete_marca_com_passo_fracionario():
    q = lambda topo, f: W.Quadro("", "linhas", ["a"], [W.Serie("x", "preto", [topo])], f)
    assert [slides_setor.formato_eixo(q(t, "pct1")) for t in (.0211, .029, .013, .16)] == ["0.0%", "0%", "0.0%", "0%"]
    assert [slides_setor.formato_eixo(q(t, "bi1")) for t in (1.3, 40, 900)] == ["#,##0.0", "#,##0", "#,##0"]


def test_ordem_dos_trimestres(S):
    ts = S.comuns(DOIS, "trimestre")
    assert ts == sorted(ts, key=ordem) and len(ts) >= 24

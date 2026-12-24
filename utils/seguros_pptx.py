"""Setorial de seguros em PowerPoint, com gráficos nativos editáveis.

Desenha o que ``utils/seguros_setorial.py`` descreve, sem refazer conta. O python-pptx cria o gráfico e a planilha
embutida; a área de plotagem é reescrita aqui porque o setorial combina colunas, linhas e rótulos em caixa no mesmo
gráfico, o que a biblioteca não oferece. Todo rótulo continua ligado ao valor da planilha: editar o dado muda o rótulo.
"""
from __future__ import annotations

from io import BytesIO
import re

from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

from utils import seguros_setorial as Q
from utils import susep_seguros as S

LARGURA, ALTURA = 13.333, 7.5
C = 'xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
TRACOS = {"tracejado": '<a:prstDash val="dash"/>', "solido": ""}


# =============================================================================
# GRÁFICO NATIVO
# =============================================================================


def _solido(cor: str) -> str:
    return f'<a:solidFill><a:srgbClr val="{cor}"/></a:solidFill>'


def _texto_xml(tamanho: float, cor: str, negrito: bool = False, rotacao: int | None = None) -> str:
    corpo = f'<a:bodyPr rot="{rotacao}" vert="horz"/>' if rotacao is not None else "<a:bodyPr/>"
    return (f'<c:txPr>{corpo}<a:lstStyle/><a:p><a:pPr><a:defRPr sz="{int(tamanho * 100)}" b="{int(negrito)}">{_solido(cor)}'
            f'<a:latin typeface="Arial"/><a:cs typeface="Arial"/></a:defRPr></a:pPr><a:endParaRPr lang="pt-BR"/></a:p></c:txPr>')


def _rotulo_xml(s: Q.Serie, pos: str, cor: str, fonte: float) -> str:
    fundo = f"<c:spPr>{_solido(s.caixa)}</c:spPr>" if s.caixa else "<c:spPr><a:noFill/><a:ln><a:noFill/></a:ln></c:spPr>"
    return (f'<c:numFmt formatCode="{_escapar(Q.FORMATOS[s.fmt])}" sourceLinked="0"/>{fundo}'
            f'{_texto_xml(fonte, cor, s.negrito)}<c:dLblPos val="{pos}"/><c:showLegendKey val="0"/><c:showVal val="1"/>'
            '<c:showCatName val="0"/><c:showSerName val="0"/><c:showPercent val="0"/><c:showBubbleSize val="0"/>')


def _escapar(t: str) -> str:
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _serie_xml(s: Q.Serie, i: int, original, fonte: float) -> str:
    """Uma série completa, na ordem de filhos que o esquema do Office exige."""
    def copia(tag):
        no = original.find(qn(tag))
        return etree.tostring(no, encoding="unicode") if no is not None else ""

    padrao = s.pos if isinstance(s.pos, str) else "t"
    pontos = ""
    for k, v in enumerate(s.valores):
        if s.rotular is not None and k not in s.rotular:
            pontos += f'<c:dLbl><c:idx val="{k}"/><c:delete val="1"/></c:dLbl>'
            continue
        cor = s.cor_negativo if s.cor_negativo and v is not None and v < 0 else s.cor_rotulo
        if v is not None and (s.posicao(k) != padrao or cor != s.cor_rotulo):
            pontos += f'<c:dLbl><c:idx val="{k}"/>{_rotulo_xml(s, s.posicao(k), cor, fonte)}</c:dLbl>'
    rotulos = f"<c:dLbls>{pontos}{_rotulo_xml(s, padrao, s.cor_rotulo, fonte)}</c:dLbls>"
    inicio = f'<c:ser {C}><c:idx val="{i}"/><c:order val="{i}"/>{copia("c:tx")}'
    if s.tipo == "coluna":
        return (f'{inicio}<c:spPr>{_solido(s.cor)}</c:spPr><c:invertIfNegative val="0"/>{rotulos}'
                f'{copia("c:cat")}{copia("c:val")}</c:ser>')
    linha = "<a:ln><a:noFill/></a:ln>" if s.traco == "nenhum" else \
        f'<a:ln w="{int(s.espessura * 12700)}" cap="rnd">{_solido(s.cor)}{TRACOS[s.traco]}<a:round/></a:ln>'
    marca = (f'<c:marker><c:symbol val="circle"/><c:size val="5"/><c:spPr>{_solido(s.cor)}<a:ln><a:noFill/></a:ln></c:spPr></c:marker>'
             if s.marcador else '<c:marker><c:symbol val="none"/></c:marker>')
    return (f'{inicio}<c:spPr>{linha}</c:spPr>{marca}{rotulos}{copia("c:cat")}{copia("c:val")}<c:smooth val="0"/></c:ser>')


def _grupo_linhas(series: list[str], ids: tuple[int, int]) -> str:
    return (f'<c:lineChart {C}><c:grouping val="standard"/><c:varyColors val="0"/>{"".join(series)}<c:marker val="1"/>'
            f'<c:axId val="{ids[0]}"/><c:axId val="{ids[1]}"/></c:lineChart>')


def _eixos_xml(g: Q.Grafico, ids, minimo, maximo, principal: bool, fonte: float) -> str:
    texto = _texto_xml(fonte, Q.GRAFITE, rotacao=-2700000 if g.inclinar else 0)
    salto = f'<c:tickLblSkip val="{2 if g.inclinar else 1}"/>'
    categoria = (f'<c:catAx {C}><c:axId val="{ids[0]}"/><c:scaling><c:orientation val="minMax"/></c:scaling>'
                 f'<c:delete val="{int(not principal)}"/><c:axPos val="b"/><c:numFmt formatCode="General" sourceLinked="0"/>'
                 f'<c:majorTickMark val="none"/><c:minorTickMark val="none"/><c:tickLblPos val="low"/>'
                 f'<c:spPr><a:ln w="6350">{_solido(Q.NEVOA)}</a:ln></c:spPr>{texto}<c:crossAx val="{ids[1]}"/><c:crosses val="autoZero"/>'
                 f'<c:auto val="0"/><c:lblAlgn val="ctr"/><c:lblOffset val="100"/>{salto}<c:noMultiLvlLbl val="1"/></c:catAx>')
    # O PowerPoint ignora a escala de um eixo de valores apagado e usa a do outro; por isso o eixo oculto
    # continua lá, sem rótulo nem traço.
    visivel = principal and g.mostrar_eixo
    # Acima do último valor útil o eixo fica em branco: é a faixa da linha flutuante.
    formato = _escapar(f'[<={g.eixo[3] * 1.0001:.6g}]{Q.FORMATOS[g.fmt_eixo]};""') if visivel else "General"
    passo = f'<c:majorUnit val="{g.eixo[2]:.6g}"/>' if visivel else ""
    valor = (f'<c:valAx {C}><c:axId val="{ids[1]}"/><c:scaling><c:orientation val="minMax"/><c:max val="{maximo:.10g}"/>'
             f'<c:min val="{minimo:.10g}"/></c:scaling><c:delete val="0"/><c:axPos val="{"l" if principal else "r"}"/>'
             f'<c:numFmt formatCode="{formato}" sourceLinked="0"/><c:majorTickMark val="none"/><c:minorTickMark val="none"/>'
             f'<c:tickLblPos val="{"nextTo" if visivel else "none"}"/><c:spPr><a:ln><a:noFill/></a:ln></c:spPr>{_texto_xml(fonte, Q.GRAFITE)}'
             f'<c:crossAx val="{ids[0]}"/><c:crosses val="{"min" if principal else "max"}"/><c:crossBetween val="between"/>{passo}</c:valAx>')
    return categoria + valor


def grafico(slide, g: Q.Grafico, x: float, y: float, w: float, h: float, *, fonte: float = 8, legenda: bool = True) -> None:
    dados = CategoryChartData()
    dados.categories = g.categorias
    for s in g.series:
        dados.add_series(s.nome, s.valores, Q.FORMATOS[s.fmt])
    quadro = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(x), Inches(y), Inches(w), Inches(h), dados)
    quadro.name = g.titulo or g.chave
    chart = quadro.chart
    raiz = chart._chartSpace.chart
    area = raiz.plotArea
    originais = area.findall(f".//{qn('c:ser')}")
    grupos = {"coluna": [], 1: [], 2: []}
    for i, (s, original) in enumerate(zip(g.series, originais)):
        grupos["coluna" if s.tipo == "coluna" else s.eixo].append(_serie_xml(s, i, original, fonte))
    for no in list(area):
        area.remove(no)
    area.append(etree.fromstring(f"<c:layout {C}/>"))
    ids, ids2 = (50010, 50020), (60010, 60020)
    if grupos["coluna"]:
        agrupa, sobre, vao = ("stacked", 100, 70) if g.empilhado else ("clustered", 0, 60)
        area.append(etree.fromstring(
            f'<c:barChart {C}><c:barDir val="col"/><c:grouping val="{agrupa}"/><c:varyColors val="0"/>{"".join(grupos["coluna"])}'
            f'<c:gapWidth val="{vao}"/><c:overlap val="{sobre}"/><c:axId val="{ids[0]}"/><c:axId val="{ids[1]}"/></c:barChart>'))
    if grupos[1]:
        area.append(etree.fromstring(_grupo_linhas(grupos[1], ids)))
    if grupos[2]:
        area.append(etree.fromstring(_grupo_linhas(grupos[2], ids2)))
    eixos = _eixos_xml(g, ids, g.eixo[0], g.eixo[1], True, fonte)
    if grupos[2]:
        eixos += _eixos_xml(g, ids2, *g.eixo2, False, fonte)
    for no in etree.fromstring(f"<r>{eixos}</r>"):
        area.append(no)

    chart.has_title = False
    for no in raiz.findall(qn("c:legend")):
        raiz.remove(no)
    if legenda and any(s.legenda for s in g.series) and len(g.series) > 1:
        ocultas = "".join(f'<c:legendEntry><c:idx val="{i}"/><c:delete val="1"/></c:legendEntry>'
                          for i, s in enumerate(g.series) if not s.legenda)
        no = etree.fromstring(f'<c:legend {C}><c:legendPos val="{"l" if g.legenda_lateral else "b"}"/>{ocultas}'
                              f'<c:overlay val="0"/>{_texto_xml(fonte, Q.GRAFITE)}</c:legend>')
        area.addnext(no)
    for no in raiz.findall(qn("c:dispBlanksAs")):
        no.set("val", "gap")


# =============================================================================
# TEXTO, CARDS E TABELAS
# =============================================================================


def _cor(hexa: str) -> RGBColor:
    return RGBColor.from_string(hexa)


def _escrever(paragrafo, marcado: str, tamanho: float, cor: str = Q.PRETO, fonte: str = "Arial", negrito: bool = False) -> None:
    for conteudo, forte, sublinhado in Q.pedacos(marcado):
        run = paragrafo.add_run()
        run.text = conteudo
        run.font.size, run.font.name = Pt(tamanho), fonte
        run.font.bold, run.font.underline = negrito or forte, sublinhado
        run.font.color.rgb = _cor(cor)


def caixa(slide, texto: str | list[str], x, y, w, h, *, tamanho: float = 10, cor: str = Q.PRETO, fonte: str = "Arial",
          negrito: bool = False, alinhar=PP_ALIGN.LEFT, ancora=MSO_ANCHOR.TOP, fundo: str | None = None):
    forma = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    quadro = forma.text_frame
    quadro.word_wrap, quadro.vertical_anchor = True, ancora
    quadro.margin_left = quadro.margin_right = Inches(.05)
    quadro.margin_top = quadro.margin_bottom = Inches(.02)
    if fundo:
        forma.fill.solid()
        forma.fill.fore_color.rgb = _cor(fundo)
    for i, linha in enumerate([texto] if isinstance(texto, str) else texto):
        p = quadro.paragraphs[0] if i == 0 else quadro.add_paragraph()
        p.alignment = alinhar
        _escrever(p, linha, tamanho, cor, fonte, negrito)
    return forma


def card(slide, x, y, w, h, raio: float = .04):
    forma = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    forma.adjustments[0] = raio
    forma.fill.background()
    forma.line.color.rgb, forma.line.width = _cor(Q.PRATA), Pt(.75)
    forma.shadow.inherit = False
    return forma


def _borda(celula, lado: str, cor: str, pontos: float, traco: str = "solid") -> None:
    pr = celula._tc.get_or_add_tcPr()
    for no in pr.findall(qn(f"a:{lado}")):
        pr.remove(no)
    linha = etree.fromstring(
        f'<a:{lado} xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" w="{int(pontos * 12700)}" cap="flat" cmpd="sng" algn="ctr">'
        f'{_solido(cor)}<a:prstDash val="{traco}"/></a:{lado}>')
    # As bordas vêm antes do preenchimento, na ordem L, R, T, B.
    ordem = ["lnL", "lnR", "lnT", "lnB"]
    antes = sum(1 for n in pr if etree.QName(n).localname in ordem[:ordem.index(lado)])
    pr.insert(antes, linha)


def _celula(celula, texto: str, tamanho: float, *, cor=Q.PRETO, negrito=False, fundo=None, alinhar=PP_ALIGN.CENTER, recuo: float = .03):
    celula.margin_left, celula.margin_right = Inches(recuo), Inches(.03)
    celula.margin_top = celula.margin_bottom = 0
    celula.vertical_anchor = MSO_ANCHOR.MIDDLE
    if fundo:
        celula.fill.solid()
        celula.fill.fore_color.rgb = _cor(fundo)
    else:
        celula.fill.background()
    p = celula.text_frame.paragraphs[0]
    p.alignment = alinhar
    celula.text_frame.word_wrap = True
    _escrever(p, texto, tamanho, cor, "Arial", negrito) if texto else None
    if not texto:
        p.font.size = Pt(tamanho)


def tabela(slide, t: Q.Tabela, x, y, w, h, *, fonte: float = 8, cabecalho: float = .5, compacta: bool = False) -> None:
    """Tabela nativa. ``h`` é a altura total; as linhas dividem o que sobra do cabeçalho."""
    grupos = any(c.grupo for c in t.colunas)
    n_cab = 2 if grupos else 1
    titulo = min(fonte, 8)
    forma = slide.shapes.add_table(len(t.linhas) + n_cab, len(t.colunas), Inches(x), Inches(y), Inches(w), Inches(h))
    forma.name = t.titulo
    tab = forma.table
    pr = tab._tbl.tblPr
    for atributo in ("firstRow", "bandRow"):
        pr.set(atributo, "0")
    estilo = pr.find(qn("a:tableStyleId"))
    if estilo is not None:
        estilo.text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"  # sem estilo e sem grade
    soma = sum(c.largura for c in t.colunas)
    for j, c in enumerate(t.colunas):
        tab.columns[j].width = Emu(int(Inches(w) * c.largura / soma))
    alturas = [cabecalho * .4, cabecalho * .6] if grupos else [cabecalho]
    for i, a in enumerate(alturas):
        tab.rows[i].height = Inches(a)
    passo = (h - cabecalho) / len(t.linhas)
    for i in range(len(t.linhas)):
        tab.rows[n_cab + i].height = Inches(passo)

    j = 0
    while j < len(t.colunas):
        c = t.colunas[j]
        if grupos and c.grupo:
            fim = j
            while fim + 1 < len(t.colunas) and t.colunas[fim + 1].grupo == c.grupo and not t.colunas[fim + 1].divisa:
                fim += 1
            if fim > j:
                tab.cell(0, j).merge(tab.cell(0, fim))
            _celula(tab.cell(0, j), c.grupo, titulo, cor=Q.BRANCO, negrito=True, fundo=Q.PRETO)
            for k in range(j, fim + 1):
                _celula(tab.cell(1, k), "" if compacta else t.colunas[k].rotulo, titulo, cor=Q.BRANCO, negrito=True, fundo=Q.PRETO)
            j = fim + 1
            continue
        if grupos:
            tab.cell(0, j).merge(tab.cell(1, j))
        _celula(tab.cell(0, j), c.rotulo, titulo if t.colunas[0].rotulo == "#" else fonte, cor=Q.BRANCO, negrito=True, fundo=Q.PRETO,
                alinhar=PP_ALIGN.CENTER if t.linhas and not c.esquerda else PP_ALIGN.LEFT if n_cab == 1 else PP_ALIGN.CENTER)
        j += 1

    maximos = {j: Q.maximo_calor(t, j) for j, c in enumerate(t.colunas) if c.calor}
    for i, linha in enumerate(t.linhas):
        faixa = "total" in linha.estilo or "faixa" in linha.estilo
        for j, (c, v) in enumerate(zip(t.colunas, linha.valores)):
            texto, cor, forte = Q.celula_formatada(t, linha, c, v)
            fundo = Q.PRETO if faixa else Q.calor(v, maximos[j]) if c.calor and not isinstance(v, str) else None
            esquerda = c.esquerda and not (linha.estilo == "total" and j == 1 and t.colunas[0].rotulo == "#")
            _celula(tab.cell(n_cab + i, j), texto, fonte, cor=Q.BRANCO if faixa else cor, negrito=forte or faixa, fundo=fundo,
                    alinhar=PP_ALIGN.LEFT if esquerda else PP_ALIGN.CENTER, recuo=.18 if "sub" in linha.estilo and j == 0 else .04)
            if "corte" in linha.estilo:
                _borda(tab.cell(n_cab + i, j), "lnB", Q.PRETO if "corte-preto" in linha.estilo else Q.LARANJA, 1.25)
            if "pontilhado" in linha.estilo:
                _borda(tab.cell(n_cab + i, j), "lnB", Q.CINZA, .75, "sysDot")
    for j, c in enumerate(t.colunas):
        if c.divisa:
            for i in range(len(t.linhas) + n_cab):
                _borda(tab.cell(i, j), "lnL", Q.BRANCO, 3)
                _borda(tab.cell(i, j - 1), "lnR", Q.BRANCO, 3)


def quadro_destaques(slide, q: Q.Quadro, x, y, w, h) -> None:
    card(slide, x, y, w, h)
    largura = min(w - .6, len(q.titulo) * .083 + .18)
    caixa(slide, q.titulo, x + .3, y - .17, largura, .34, tamanho=13, fonte="Calibri", negrito=True, fundo=Q.BRANCO,
          ancora=MSO_ANCHOR.MIDDLE)
    # Corpo do maior tamanho que cabe: linhas estimadas pela largura útil de cada nível.
    for tamanho in (12, 11.5, 11, 10.5, 10, 9.5, 9, 8.5):
        por_linha = lambda nivel: (w - .5 - .28 * nivel) * 72 / (tamanho * .455)
        linhas = sum(-(-len(re.sub(r"\*\*|__", "", i.texto)) // por_linha(i.nivel)) for i in q.itens)
        espacos = sum(1 for i in q.itens if i.nivel == 0)
        if (linhas * 1.2 + espacos * .7) * tamanho / 72 <= h - .3:
            break
    forma = slide.shapes.add_textbox(Inches(x + .12), Inches(y + .18), Inches(w - .24), Inches(h - .25))
    quadro = forma.text_frame
    quadro.word_wrap = True
    for n, item in enumerate(q.itens):
        p = quadro.paragraphs[0] if n == 0 else quadro.add_paragraph()
        p.space_before = Pt(tamanho * .7 if item.nivel == 0 and n else 0)
        _escrever(p, item.texto, tamanho, fonte="Calibri")
        margem = Inches(.22 + .28 * item.nivel)
        pr = p._p.get_or_add_pPr()
        pr.set("marL", str(margem))
        pr.set("indent", str(-Inches(.2)))
        marca, letra = ("ü", "Wingdings") if item.marca else ("§", "Wingdings")
        for no in etree.fromstring(
                f'<r xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:buClr><a:srgbClr val="{Q.LARANJA}"/></a:buClr>'
                f'<a:buFont typeface="{letra}"/><a:buChar char="{marca}"/></r>'):
            pr.append(no)


# =============================================================================
# SLIDES
# =============================================================================


class Deck:
    def __init__(self, rodape: str):
        self.prs = Presentation()
        self.prs.slide_width, self.prs.slide_height = Inches(LARGURA), Inches(ALTURA)
        self.rodape = rodape

    def slide(self, titulo: str, notas: list[str] | None = None):
        s = self.prs.slides.add_slide(self.prs.slide_layouts[6])
        caixa(s, titulo, .45, .28, 9.2, .45, tamanho=20, cor=Q.LARANJA, fonte="Calibri", negrito=True, ancora=MSO_ANCHOR.MIDDLE)
        if notas:
            altura = .13 * sum(1 + len(n) // 240 for n in notas) + .04
            caixa(s, notas, .45, 7.12 - altura, 12.4, altura, tamanho=7.5, cor=Q.GRAFITE)
        caixa(s, self.rodape, .45, 7.14, 6, .22, tamanho=8, cor=Q.GRAFITE)
        caixa(s, str(len(self.prs.slides)), 12.2, 7.14, .7, .22, tamanho=8, cor=Q.GRAFITE, alinhar=PP_ALIGN.RIGHT)
        return s

    def bytes(self) -> bytes:
        saida = BytesIO()
        self.prs.save(saida)
        return saida.getvalue()


def _com_titulo(slide, g: Q.Grafico, x, y, w, h, **k) -> None:
    caixa(slide, g.titulo, x + .15, y, w - .3, .28, tamanho=11, negrito=True)
    grafico(slide, g, x, y + .27, w, h - .27, **k)


def _tabela_com_titulo(slide, t: Q.Tabela, x, y, w, h, **k) -> None:
    caixa(slide, t.titulo, x, y, w, .28, tamanho=10.5, negrito=True)
    tabela(slide, t, x, y + .32, w, h - .32, **k)


def _slide_ramos(deck: Deck, dados: dict, trio, trimestral: bool) -> None:
    s = deck.slide(Q.titulo_ramos(dados, trio, trimestral))
    caixa(s, [f"**{a}** = {b}" for a, b in Q.DEFINICOES], 8.8, .22, 4.35, .6, tamanho=8, cor=Q.GRAFITE)
    for i, ramo in enumerate(trio):
        x = .4 + i * 4.22
        card(s, x, 1.0, 4.1, 6.0, .03)
        cima, baixo = Q.graficos_ramo(dados, ramo, trimestral)
        _com_titulo(s, cima, x + .05, 1.1, 4.0, 2.65, fonte=8)
        grafico(s, baixo, x + .05, 3.8, 4.0, 2.55, fonte=8)
        caixa(s, S.DESCRICAO[ramo], x + .3, 6.38, 3.5, .56, tamanho=9, cor=Q.GRAFITE, alinhar=PP_ALIGN.CENTER,
              ancora=MSO_ANCHOR.MIDDLE)


def gerar(dados: dict) -> bytes:
    """O setorial completo, na ordem do material original."""
    deck = Deck(Q.fonte(dados))
    base = "Overview do Setor | Dados Susep"
    periodos = Q.periodos_participacao(dados)

    s = deck.slide("Overview do Setor de Seguros e Principais Ramos", [S.NOTA_ROE])
    quadro_destaques(s, Q.destaques_setor(dados), .45, 1.15, 5.7, 5.72)
    quadro_destaques(s, Q.destaques_ramos(dados), 6.4, 1.15, 6.5, 5.72)

    s = deck.slide(f"{base} | Evolução Anual")
    _com_titulo(s, Q.grafico_premios(dados), .4, .95, 6.2, 2.85)
    _com_titulo(s, Q.grafico_demais(dados), 6.75, .95, 6.2, 2.85)
    caixa(s, [f"**{a}:** {b}" for a, b in Q.NOTAS_RAMOS], .45, 3.82, 12.4, .6, tamanho=8, cor=Q.GRAFITE)
    _com_titulo(s, Q.grafico_indices(dados), .4, 4.5, 6.2, 2.6)
    _com_titulo(s, Q.grafico_receitas_simples(dados), 6.75, 4.5, 6.2, 2.6)

    s = deck.slide(f"{base} | Evolução Anual", [S.NOTA_ROE])
    _com_titulo(s, Q.grafico_ativos(dados), .4, .95, 6.2, 2.95)
    _com_titulo(s, Q.grafico_pla_cmr(dados), 6.75, .95, 6.2, 2.95)
    _com_titulo(s, Q.grafico_indices(dados), .4, 4.0, 6.2, 2.9)
    _com_titulo(s, Q.grafico_resultado(dados), 6.75, 4.0, 6.2, 2.9)

    for p in periodos:
        t = Q.tabela_participacao(dados, p)
        s = deck.slide(f"{base} | Consolidado", t.notas)
        _com_titulo(s, Q.grafico_receitas(dados), .35, .95, 6.0, 2.8)
        _com_titulo(s, Q.grafico_premios(dados), .35, 3.85, 6.0, 2.85)
        _tabela_com_titulo(s, t, 6.55, .9, 6.4, 5.75, fonte=8, cabecalho=.62)

    tabelas = [Q.tabela_variacao(dados, p) for p in periodos]
    s = deck.slide(f"{base} | Market Share e Variação", tabelas[-1].notas)
    largura = 6.1 if len(tabelas) == 2 else 8.5
    for i, t in enumerate(tabelas):
        _tabela_com_titulo(s, t, .45 + i * 6.35, .9, largura, 5.75, fonte=8, cabecalho=.5)

    for p in periodos:
        t = Q.tabela_previdencia(dados, p)
        g = Q.grafico_previdencia(dados)
        s = deck.slide(f"{base} | Consolidado", [g.nota, *t.notas])
        _com_titulo(s, Q.grafico_receitas(dados), .35, .95, 6.0, 2.75)
        _com_titulo(s, g, .35, 3.8, 6.0, 2.75)
        _tabela_com_titulo(s, t, 6.6, 1.5, 6.3, 4.3, fonte=9, cabecalho=.75)

    for p in periodos:
        t = Q.tabela_composicao(dados, p)
        s = deck.slide(f"{base} | Consolidado", t.notas)
        _tabela_com_titulo(s, t, .9, .9, 10.5, 5.75, fonte=8.5, cabecalho=.62)

    t = Q.tabela_concentracao(dados)
    s = deck.slide(f"{base} | Concentração", t.notas)
    _com_titulo(s, Q.grafico_concentracao(dados), .45, .9, 12.4, 2.6)
    _tabela_com_titulo(s, t, .45, 3.6, 12.4, 3.05, fonte=9, cabecalho=.45)

    t = Q.tabela_modelos(dados)
    s = deck.slide(f"{base} | Modelos de Negócio", t.notas)
    _tabela_com_titulo(s, t, .45, .85, 12.4, 5.6, fonte=8.5, cabecalho=.5)

    for trimestral in (False, True):
        for trio in Q.TRIOS:
            _slide_ramos(deck, dados, trio, trimestral)

    t = Q.tabela_resumo_trimestral(dados)
    s = deck.slide(f"{base} | {t.titulo}", t.notas)
    tabela(s, t, .45, 1.1, 12.4, 4.6, fonte=9, cabecalho=.6)

    for t in (Q.tabela_resseguradoras(dados), Q.tabela_cessoes(dados)):
        s = deck.slide("Overview do Setor | Dados Susep | Resseguradoras", t.notas)
        _tabela_com_titulo(s, t, .45, .95, 12.4, 5.4, fonte=9, cabecalho=.55)

    cima, baixo = Q.tabela_retrocessao(dados), Q.tabela_retrocessionarias(dados)
    s = deck.slide("Overview do Setor | Dados Susep | Retrocessão", cima.notas)
    _tabela_com_titulo(s, cima, .45, .85, 12.4, 2.65, fonte=9, cabecalho=.25)
    _tabela_com_titulo(s, baixo, .45, 3.6, 12.4, 3.1, fonte=8.5, cabecalho=.25)
    return deck.bytes()


def gerar_companhia(dados: dict, coenti: str) -> bytes:
    """Ficha de uma companhia: balanço, DRE e desempenho."""
    ficha = S.ficha(dados, coenti)
    deck = Deck(f"Fonte: SUSEP/SES – data-base {S.mes_curto(ficha.periodos[-1].fim)}")
    nome = S.nome_companhia(ficha.nome)
    s = deck.slide(f"{nome} | Balanço")
    tabela(s, Q.tabela_balanco(ficha), .6, .95, 12.1, 4.75, fonte=9, cabecalho=.3, compacta=True)
    tabela(s, Q.tabela_indicadores_balanco(ficha), .6, 5.85, 12.1, 1.2, fonte=9, cabecalho=.2)
    s = deck.slide(f"{nome} | Demonstração de Resultado", [*Q.tabela_dre(ficha).notas, S.NOTA_ROE])
    tabela(s, Q.tabela_dre(ficha), .6, .9, 12.1, 4.3, fonte=8, cabecalho=.28, compacta=True)
    tabela(s, Q.tabela_indicadores_dre(ficha), .6, 5.28, 12.1, 1.5, fonte=8, cabecalho=.17)
    s = deck.slide(f"{nome} | Desempenho", [S.NOTA_ROE])
    grafico(s, Q.grafico_companhia(ficha), .6, .85, 12.1, 2.95, fonte=9)
    tabela(s, Q.tabela_desempenho(ficha), .6, 3.9, 12.1, 3.0, fonte=9, cabecalho=.22)
    return deck.bytes()

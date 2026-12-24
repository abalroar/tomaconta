"""PowerPoint das vistas de setor no padrão de comitê do Itaú BBA: gráficos e tabelas nativos, editáveis.

Slide de 13,33 × 7,5 pol. com o espaço do logo (alto à esquerda) e do rodapé livre, para colar no template do banco, que não fica
neste repositório. Fonte Itau Display Pro; onde ela não estiver instalada, o PowerPoint troca pela fonte padrão.
"""
from __future__ import annotations

import io
import math
from dataclasses import replace

from . import mascara
from .exportar import paginar, tom_hex
from .vistas import Linha, Tab, texto
from .vistas_setor import PALETA, Pagina, Quadro

XBOLD, REGULAR, LIGHT = "Itau Display Pro XBold", "Itau Display Pro", "Itau Display Pro Light"
TITULO, CORPO, SECUNDARIO, NUMERO = "000512", "262626", "595959", "1F2A44"
BORDA, LISTRA, GRADE = "BFBFBF", "F2F2F2", "E3E5E9"
CORES = {k: v[0].lstrip("#") for k, v in PALETA.items()} | {"preto": TITULO}
W, H = 13.333, 7.5                                        # polegadas
X0, X1, Y0, Y1 = .4, 12.93, .95, 6.5                      # área útil; abaixo de Y1 fica só a linha de fontes
RAIO = .1
LINHAS = 18                                               # por tabela; com mais, a prévia do macOS e do iPhone passa do rodapé
FMT = {"bi0": "#,##0", "bi1": "#,##0.0", "pct1": "0.0%", "pct0": "0%"}


# ================================================================ peças
def _escreve(tf, partes: list[list[tuple]], alinh=None, depois: float = 0) -> None:
    """Parágrafos feitos de trechos (texto, fonte, corpo, cor). O formato vai em cada trecho, que é onde todo programa lê."""
    from pptx.dml.color import RGBColor
    from pptx.util import Pt

    for i, trechos in enumerate(partes):
        par = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        if alinh is not None:
            par.alignment = alinh
        par.space_after = Pt(depois)
        for t, fonte, corpo, cor in trechos:
            r = par.add_run()
            r.text = t
            r.font.name, r.font.size, r.font.color.rgb = fonte, Pt(corpo), RGBColor.from_string(cor)
            r.font.bold = fonte == XBOLD                                      # mantém a hierarquia onde a fonte do banco não está instalada
        corpo = trechos[-1][2] if trechos else 10
        par._p.get_or_add_endParaRPr().set("sz", str(int(corpo * 100)))


def _caixa(slide, x, y, w, h, partes, alinh=None, meio: bool = False, fundo: str | None = None, margem: float = 0, depois: float = 0):
    from pptx.dml.color import RGBColor
    from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE
    from pptx.util import Inches

    s = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = s.text_frame
    tf.word_wrap, tf.auto_size = True, MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = Inches(margem)
    tf.margin_top = tf.margin_bottom = 0
    if meio:
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    if fundo:
        s.fill.solid()
        s.fill.fore_color.rgb = RGBColor.from_string(fundo)
    _escreve(tf, partes, alinh, depois)
    return s


def _moldura(slide, x, y, w, h, titulo: str = "") -> None:
    """Quadro de cantos arredondados, sem fundo, com o título por cima da borda. O raio é igual em todos os tamanhos."""
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Inches, Pt

    s = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    s.adjustments[0] = RAIO / min(w, h)
    s.fill.background()
    s.line.color.rgb, s.line.width = RGBColor.from_string(BORDA), Pt(.75)
    s.shadow.inherit = False
    if titulo:
        larg = min(w - .24, len(titulo) * .083 + .16)
        _caixa(slide, x + .12, y - .11, larg, .22, [[(titulo, XBOLD, 11, TITULO)]], meio=True, fundo="FFFFFF", margem=.06)


def _novo(prs, titulo: str, fonte: str):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    _caixa(s, 1.1, .15, X1 - 1.1, .45, [[(titulo, XBOLD, 18, TITULO)]], meio=True)
    if fonte:
        _caixa(s, X0, Y1 + .06, X1 - X0, .3, [[(fonte + " Elaboração Itaú BBA.", LIGHT, 9, SECUNDARIO)]])
    return s


# ================================================================ gráficos
def escala(q: Quadro) -> tuple[float, float | None]:
    """(fim do eixo, passo). Fixos, para o arquivo abrir igual em qualquer programa."""
    if q.tipo == "pilha" and q.formato == "pct0":
        return 1.0, .2
    if q.maximo:
        return q.maximo * 1.2, None
    topo = topo_do(q)
    if topo <= 0:
        return 1.0, None
    if q.tipo in ("colunas", "barras"):
        return topo * 1.2, None
    base = 10 ** math.floor(math.log10(topo * 1.08))
    passos = {1: .2, 1.2: .2, 1.5: .5, 2: .5, 2.5: .5, 3: .5, 4: 1, 5: 1, 6: 1, 8: 2, 10: 2}
    fim = next(k for k in passos if k * base >= topo * 1.08)
    return fim * base, passos[fim] * base


def formato_eixo(q: Quadro) -> str:
    """Uma casa quando o passo é fracionário; sem ela, 2,5% e 3% apareceriam como a mesma marca."""
    pct, passo = q.formato.startswith("pct"), escala(q)[1]
    x = (passo or 1) * (100 if pct else 1)
    fino = abs(x - round(x)) > 1e-9
    return ("0.0%" if fino else "0%") if pct else ("#,##0.0" if fino else "#,##0")


def topo_do(q: Quadro) -> float:
    if q.tipo == "pilha":
        return max((sum(s.vals[i] or 0 for s in q.series) for i in range(len(q.cats))), default=0)
    return max((v for s in q.series for v in s.vals if v is not None), default=0)


def categorias(q: Quadro) -> list[str]:
    """Categorias com a segunda linha do eixo e um asterisco onde a regra muda (o texto vai na nota)."""
    marcas = {i for i, _ in q.quebras}
    return [c + ("*" if i in marcas else "") + (f"\n{q.rodape[i]}" if q.rodape else "") for i, c in enumerate(q.cats)]


def _regra(t: str) -> str:
    """'Bradesco: nova lista' e 'Res. 4.966' por extenso."""
    banco, _, resto = t.partition(": ")
    return f"a nova lista de setores do {banco}" if resto else "a Res. CMN 4.966 nos ativos problemáticos"


def nota(*qs: Quadro) -> str:
    """O que o asterisco do eixo quer dizer e a nota de cada gráfico, sem repetir."""
    marcas: dict[str, list[str]] = {}
    for q in qs:
        for i, texto_ in q.quebras:
            atual = marcas.setdefault(q.cats[i], [])
            atual += [r for t in texto_.split(" e ") if (r := _regra(t)) not in atual]
    partes = [f"* Desde {data}, os dados refletem {' e '.join(rs)}." for data, rs in marcas.items()]
    return " ".join(dict.fromkeys(partes + [q.nota for q in qs if q.nota]))


def grafico(slide, q: Quadro, x, y, w, h) -> None:
    from lxml import etree
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_MARKER_STYLE
    from pptx.oxml.ns import qn
    from pptx.util import Inches, Pt

    cor = RGBColor.from_string
    tipo = {"pilha": XL_CHART_TYPE.COLUMN_STACKED, "colunas": XL_CHART_TYPE.COLUMN_CLUSTERED, "barras": XL_CHART_TYPE.BAR_CLUSTERED,
            "linhas": XL_CHART_TYPE.LINE_MARKERS}[q.tipo]
    dados = CategoryChartData(number_format=FMT[q.formato])
    dados.categories = categorias(q)
    for s in q.series:
        dados.add_series(s.nome, s.vals)
    if q.totais:
        dados.add_series("Total", [None if t is None else 0 for t in q.totais])
    ch = slide.shapes.add_chart(tipo, Inches(x), Inches(y), Inches(w), Inches(h), dados).chart
    ch.font.size, ch.font.name, ch.font.color.rgb = Pt(9), REGULAR, cor(CORPO)
    ch.has_title = False
    ch.has_legend = len(q.series) > 1
    if ch.has_legend:
        ch.legend.position, ch.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
        ch.legend.font.size, ch.legend.font.name, ch.legend.font.color.rgb = Pt(10), REGULAR, cor(CORPO)
    ev, ec = ch.value_axis, ch.category_axis
    ev.minimum_scale = 0
    fim, passo = escala(q)
    ev.maximum_scale = fim
    if passo:
        ev.major_unit = passo
    ev.format.line.fill.background()
    ev.has_major_gridlines = q.tipo in ("pilha", "linhas")
    if ev.has_major_gridlines:
        ev.major_gridlines.format.line.color.rgb, ev.major_gridlines.format.line.width = cor(GRADE), Pt(.5)
        ev.tick_labels.font.size, ev.tick_labels.font.color.rgb = Pt(9), cor(SECUNDARIO)
        ev.tick_labels.number_format, ev.tick_labels.number_format_is_linked = formato_eixo(q), False
    else:
        ev.visible = False
    ec.format.line.color.rgb = cor(BORDA)
    ec.tick_labels.font.size, ec.tick_labels.font.color.rgb = Pt(9 if q.tipo != "barras" else 10), cor(CORPO)
    if q.tipo == "barras":
        ec.reverse_order = True
    plot = ch.plots[0]
    if q.tipo != "linhas":
        plot.gap_width = 45
        plot.overlap = 100 if q.tipo == "pilha" else 0

    def rotulo(ponto, s_: str, posicao, tinta: str, fonte: str = XBOLD, corpo: float = 9) -> None:
        dl = ponto.data_label
        dl.position = posicao
        _escreve(dl.text_frame, [[(s_, fonte, corpo, tinta)]])                # texto pronto, no formato brasileiro

    pilha = topo_do(q)
    for s, dado in zip(plot.series, q.series):
        c = CORES[dado.cor]
        cheios = [i for i, v in enumerate(dado.vals) if v is not None]
        if q.tipo == "linhas":
            s.smooth = False
            s.format.line.color.rgb, s.format.line.width = cor(c), Pt(2)
            s.marker.style, s.marker.size = XL_MARKER_STYLE.CIRCLE, 6
            s.marker.format.fill.solid()
            s.marker.format.fill.fore_color.rgb = cor(c)
            s.marker.format.line.color.rgb = cor("FFFFFF")
            for i in cheios[-1:]:
                rotulo(s.points[i], mascara.fmt(dado.vals[i], q.formato), XL_LABEL_POSITION.RIGHT, CORPO)
            continue
        s.format.fill.solid()
        s.format.fill.fore_color.rgb = cor(c)
        s.format.line.color.rgb, s.format.line.width = cor("FFFFFF"), Pt(.75)
        for i in cheios:
            t = mascara.fmt(dado.vals[i], q.formato)
            if q.tipo == "pilha":
                if dado.vals[i] / pilha >= .05:                               # fatia menor que o texto fica sem número; a tabela traz
                    rotulo(s.points[i], t, XL_LABEL_POSITION.CENTER, PALETA[dado.cor][2].lstrip("#"))
            else:
                rotulo(s.points[i], t, XL_LABEL_POSITION.OUTSIDE_END, CORPO, REGULAR if q.tipo == "colunas" else XBOLD, 9 if q.tipo == "colunas" else 10)
        if q.ultimo_forte and cheios and cheios[-1] == len(q.cats) - 1:
            pt = s.points[cheios[-1]]
            pt.format.fill.solid()
            pt.format.fill.fore_color.rgb = cor(TITULO)
    if q.totais:                                                              # série vazia no alto da pilha: o rótulo dela é o total
        st = plot.series[len(q.series)]
        st.format.fill.background()
        for i, v in enumerate(q.totais):
            if v is not None:
                rotulo(st.points[i], mascara.fmt(v, q.formato), XL_LABEL_POSITION.INSIDE_BASE, TITULO, corpo=10)
        if ch.has_legend:
            le = etree.Element(qn("c:legendEntry"))
            etree.SubElement(le, qn("c:idx")).set("val", str(len(q.series)))
            etree.SubElement(le, qn("c:delete")).set("val", "1")
            ch.legend._element.insert(1, le)


# ================================================================ slides
def _kpis(slide, p: Pagina) -> float:
    """Cartões de indicador. Devolve onde o conteúdo seguinte começa."""
    n, vao, h = len(p.kpis), .2, 1.0
    w = (X1 - X0 - vao * (n - 1)) / n
    for i, k in enumerate(p.kpis):
        x = X0 + i * (w + vao)
        _moldura(slide, x, Y0 - .1, w, h)
        _caixa(slide, x, Y0 - .1, w, h, [[(k.valor, XBOLD, 16, NUMERO)], [(k.rotulo, REGULAR, 10, CORPO)]] + [[(t[:1].upper() + t[1:], REGULAR, 10, SECUNDARIO)] for t in k.detalhe.split("; ")],
               meio=True, margem=.12)
    return Y0 - .1 + h + .28


def _rodape(slide, qs: list[Quadro]) -> float:
    """Notas dos gráficos logo acima da fonte. Devolve onde os quadros terminam."""
    t = nota(*qs)
    if not t:
        return Y1
    h = .17 * math.ceil(len(t) * .064 / (X1 - X0))
    _caixa(slide, X0, Y1 - h, X1 - X0, h, [[(t, REGULAR, 9, SECUNDARIO)]])
    return Y1 - h - .08


def _slide_grande(slide, p: Pagina, qs: list[Quadro]) -> None:
    """Um ou dois gráficos lado a lado, cada um no seu quadro."""
    y = _kpis(slide, p) if p.kpis else Y0 + .05
    base = _rodape(slide, qs)
    vao = .25
    w = (X1 - X0 - vao * (len(qs) - 1)) / len(qs)
    for i, q in enumerate(qs):
        x = X0 + i * (w + vao)
        _moldura(slide, x, y, w, base - y, q.titulo)
        grafico(slide, q, x + .08, y + .16, w - .16, base - y - .22)


def _sem_inicio_vazio(q: Quadro) -> tuple[Quadro, int]:
    """O gráfico a partir da primeira data com dado e quantas datas saíram. A prévia do macOS e do iPhone ignora ponto vazio e
    desenharia as barras sob as datas erradas."""
    n = next((i for i in range(len(q.cats)) if any(s.vals[i] is not None for s in q.series)), 0)
    if not n:
        return q, 0
    return replace(q, cats=q.cats[n:], series=[replace(s, vals=s.vals[n:]) for s in q.series], quebras=[(i - n, t) for i, t in q.quebras if i > n]), n


def _slide_pequenos(slide, qs: list[Quadro], colunas: int) -> None:
    """Um quadro por setor, com a exposição em cima e os problemáticos embaixo."""
    vao, alt = .2, (_rodape(slide, qs) - Y0 - .05 - .3) / 2
    w = (X1 - X0 - vao * (colunas - 1)) / colunas
    for n, (exp, prob) in enumerate(zip(qs[::2], qs[1::2])):
        x, y = X0 + (n % colunas) * (w + vao), Y0 + .05 + (n // colunas) * (alt + .3)
        setor, _, _ = exp.titulo.partition(":")
        _moldura(slide, x, y, w, alt, setor)
        meio = alt * .53
        for q, y0, h, legenda in ((exp, y + .14, meio - .14, "Exposição (R$ bi)"), (prob, y + meio, alt - meio - .04, "Problemáticos (% da exposição)")):
            _caixa(slide, x + .12, y0, w - .24, .17, [[(legenda, REGULAR, 9, SECUNDARIO)]])
            q, vazias = _sem_inicio_vazio(q)
            passo = (w - .1) / (len(q.cats) + vazias)                         # as barras ficam sob as mesmas datas do gráfico de cima
            grafico(slide, q, x + .05 + vazias * passo, y0 + .14, w - .1 - vazias * passo, h - .14)


def _linhas_texto(l: Linha, larguras: list[float]) -> int:
    """Quantas linhas de texto a linha da tabela ocupa, estimadas pela largura da coluna (corpo 10)."""
    textos = [l.rotulo] + [texto(c) if c is not None and c.v is not None else "" for c in l.cels]
    return max(math.ceil(len(t) * .074 / (w - .1)) if t else 1 for t, w in zip(textos, larguras))


def _fio_esquerdo(celula, cor: str) -> None:
    from lxml import etree

    ns = "http://schemas.openxmlformats.org/drawingml/2006/main"
    ln = etree.fromstring(f'<a:lnL xmlns:a="{ns}" w="9525"><a:solidFill><a:srgbClr val="{cor}"/></a:solidFill></a:lnL>')
    celula._tc.get_or_add_tcPr().insert(0, ln)                                # o esquema pede as bordas antes do preenchimento


def _tabelas(prs, novo, t: Tab, pesos=None) -> None:
    """Uma tabela, em quantos slides precisar. `novo(i, n)` cria cada slide."""
    from pptx.dml.color import RGBColor
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Inches

    cor = RGBColor.from_string
    n_col, w = 1 + len(t.colunas), X1 - X0
    w1 = min(w * .3, max(1.7, max([len(l.rotulo) for l in t.linhas] + [len(t.canto)]) * .078 + .3))
    cab = 2 if t.grupos else 1                                                # com várias colunas por banco, o nome dele fica em cima
    if t.grupos:
        w1 = 2.6
    pesos = pesos or [1] * len(t.colunas)
    inicios = {1 + sum(n for _, n in t.grupos[:i]) for i in range(len(t.grupos))}
    larguras = [w1] + [(w - w1) * p / sum(pesos) for p in pesos]
    de_texto = any(c is not None and c.f == "txt" and isinstance(c.v, str) and len(c.v) > 20 for l in t.linhas for c in l.cels)
    if de_texto:                                                              # pagina pela altura, porque o texto quebra linha
        alt = lambda l: .12 + .168 * _linhas_texto(l, larguras)               # noqa: E731
        paginas, usado = [[]], 0.0
        for l in t.linhas:
            if usado + alt(l) > Y1 - Y0 - .32 or (l.estilo == "grp" and paginas[-1]):
                paginas.append([])
                usado = 0.0
            paginas[-1].append(l)
            usado += alt(l)
    else:
        alt = None
        paginas = paginar(t.linhas, LINHAS)
    for i, linhas in enumerate(paginas):
        s = novo(i, len(paginas))
        cheias = sum(1 for l in linhas if l.estilo != "sep")
        h = min(.3, (Y1 - Y0 - .1 * (len(linhas) - cheias)) / (cheias + cab))
        alturas = [h] * cab + [(alt(l) if alt else .1 if l.estilo == "sep" else h) for l in linhas]
        forma = s.shapes.add_table(len(linhas) + cab, n_col, Inches(X0), Inches(Y0 - .1), Inches(w), Inches(sum(alturas)))
        tab = forma.table
        forma._element.graphic.graphicData.tbl.tblPr.find("{http://schemas.openxmlformats.org/drawingml/2006/main}tableStyleId").text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"
        tab.first_row = tab.horz_banding = False
        for j, x in enumerate(larguras):
            tab.columns[j].width = Inches(x)
        for r, x in enumerate(alturas):
            tab.rows[r].height = Inches(x)

        def cel(r, j, s_, fonte=REGULAR, tinta=CORPO, fundo=None, recuo=0.0, corpo=10):
            c = tab.cell(r, j)
            c.margin_left, c.margin_right, c.margin_top, c.margin_bottom = Inches(.08 + recuo), Inches(.05), 0, 0
            c.vertical_anchor = MSO_ANCHOR.MIDDLE
            _escreve(c.text_frame, [[(s_, fonte, corpo, tinta)]], PP_ALIGN.LEFT if j == 0 or (de_texto and pesos[j - 1] > 1) else PP_ALIGN.CENTER)
            if fundo:
                c.fill.solid()
                c.fill.fore_color.rgb = cor(fundo)
            else:
                c.fill.background()
            if j in inicios:                                                  # fio entre um banco e o seguinte
                _fio_esquerdo(c, "FFFFFF" if r < cab else BORDA)

        if t.grupos:
            cel(0, 0, "", XBOLD, "FFFFFF", TITULO)
            for ini, (nome, n) in zip(sorted(inicios), t.grupos):
                for j in range(ini, ini + n):
                    cel(0, j, nome if j == ini else "", XBOLD, "FFFFFF", TITULO, corpo=11)
                if n > 1:
                    tab.cell(0, ini).merge(tab.cell(0, ini + n - 1))
        for j, nome in enumerate([t.canto, *t.colunas]):
            cel(cab - 1, j, nome, XBOLD, "FFFFFF", TITULO)
        zebra = 0
        for r, l in enumerate(linhas, cab):
            forte = l.estilo in ("forte", "grp")
            zebra = 0 if l.estilo in ("sep", "grp") else zebra + 1
            fundo = LISTRA if zebra and zebra % 2 == 0 else None
            cel(r, 0, l.rotulo, XBOLD if forte else REGULAR, TITULO if forte else CORPO, fundo, .12 if l.estilo == "recuo" else 0, 1 if l.estilo == "sep" else 10)
            for j in range(1, n_col):
                c = l.cels[j - 1] if j - 1 < len(l.cels) else None
                vazio = "" if c is None or l.estilo in ("grp", "sep") else t.vazio
                cel(r, j, texto(c) if c is not None and c.v is not None else vazio, XBOLD if forte else REGULAR, TITULO if forte else CORPO,
                    tom_hex(c.tom) if c is not None and c.tom is not None else fundo, corpo=1 if l.estilo == "sep" else 10)


def _ressalvas(slide, textos: list[str], recorte: str) -> None:
    """'Termo: explicação', com o termo em negrito."""
    _moldura(slide, X0, Y0 + .05, X1 - X0, Y1 - Y0 - .05, recorte)
    partes = []
    for t in textos:
        termo, _, resto = t.partition(": ")
        partes.append([(termo + ": ", XBOLD, 11, CORPO), (resto, REGULAR, 11, CORPO)])
    _caixa(slide, X0 + .2, Y0 + .3, X1 - X0 - .4, Y1 - Y0 - .5, partes, depois=8)


def pptx(p: Pagina, extras: list[tuple[str, str, Tab]] = ()) -> bytes:
    """Gráficos, tabela, tabelas que acompanham e, no fim, as ressalvas do recorte."""
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(W), Inches(H)
    titulo, fonte = p.conclusao or p.titulo, p.fonte
    grupos = [p.quadros[i:i + p.por_slide] for i in range(0, len(p.quadros), p.por_slide)]
    pequenos = p.por_slide > 2
    if pequenos:                                          # pares por slide: 4 × 2 com até 6 datas, 3 × 2 com mais
        colunas = 4 if len(p.quadros[0].cats) <= 6 else 3
        grupos = [p.quadros[i:i + 4 * colunas] for i in range(0, len(p.quadros), 4 * colunas)]
    for i, qs in enumerate(grupos):
        s = _novo(prs, titulo + (f" ({i + 1}/{len(grupos)})" if len(grupos) > 1 else ""), fonte)
        _slide_pequenos(s, qs, colunas) if pequenos else _slide_grande(s, p, qs)

    def novo(rotulo):
        if isinstance(rotulo, tuple):
            return lambda i, n: _novo(prs, rotulo[min(i, len(rotulo) - 1)], fonte)
        return lambda i, n: _novo(prs, rotulo + (f" ({i + 1}/{n})" if n > 1 else ""), fonte)
    for rotulo, t in p.partes or [(p.conclusao_tabela or p.titulo, p.tabela)]:
        if t is not None:
            _tabelas(prs, novo(rotulo), t, p.pesos)
    for _, rotulo, t in extras:
        _tabelas(prs, novo(rotulo), t)
    if p.avisos:
        _ressalvas(_novo(prs, "Ressalvas para a leitura dos dados", fonte), p.avisos, p.titulo)
    saida = io.BytesIO()
    prs.save(saida)
    return saida.getvalue()

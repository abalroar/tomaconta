"""Exporta uma vista (vistas.py) para Excel e PowerPoint com tabela e gráficos nativos, editáveis.

Disposição de slide 16:9 nos dois formatos: a tabela ocupa a área inteira; um gráfico ocupa a área inteira,
dois ficam em cima e embaixo com a largura toda, três ou quatro vão para os quatro cantos.
"""
from __future__ import annotations

import io
from dataclasses import replace

from . import mascara, quadros
from .vistas import Graf, Linha, Tab, Vista, n_barras, texto

LINHA = {b: quadros.cor(b, "claro") for b in quadros.CORES}     # cor de cada banco nas séries e nos rótulos de dados
FUNDO = {b: quadros.cor(b, "fundo").lstrip("#") for b in quadros.CORES}   # cabeçalho com o nome do banco
CM = 360000                                 # EMU por centímetro
SLIDE_W, SLIDE_H = 33.867, 19.05            # 16:9 em cm
FMT_XL = {"bi0": "#,##0", "bi1": "#,##0.0", "pct1": "0.0%", "pct0": "0%", "x1": "0.0", "int": "#,##0", "var": "+0.0%;-0.0%", "txt": "@",
          "pp": "[>=0.05]+0.0;[<=-0.05]-0.0;0.0"}


def caixas(n: int, x0: float, y0: float, w: float, h: float, vao: float = 0.4) -> list[tuple]:
    """Onde cada gráfico fica: 1 = área inteira; 2 = em cima e embaixo; 3 ou 4 = quatro cantos."""
    if n <= 1:
        return [(x0, y0, w, h)]
    if n == 2:
        hh = (h - vao) / 2
        return [(x0, y0, w, hh), (x0, y0 + hh + vao, w, hh)]
    ww, hh = (w - vao) / 2, (h - vao) / 2
    return [(x0 + (ww + vao) * (i % 2), y0 + (hh + vao) * (i // 2), ww, hh) for i in range(min(n, 4))]


def tom_hex(tom: float) -> str:
    """O mesmo laranja da página, misturado ao branco: 0 = quase branco, 1 = mais forte."""
    a = 0.06 + 0.64 * tom
    return "".join(f"{round(255 + (c - 255) * a):02X}" for c in (0xEC, 0x70, 0x00))


def _recorte(g: Graf, tipo: str, n_graficos: int) -> Graf:
    """Barras mostram só os últimos trimestres, para caber um rótulo em cada barra."""
    if tipo != "barras":
        return g
    n = n_barras(n_graficos)
    return Graf(g.titulo, g.categorias[-n:], [(b, v[-n:]) for b, v in g.series], g.formato)


def _posicoes(g: Graf) -> dict[str, str]:
    """Rótulo do último ponto de cada linha: à direita; quando duas linhas terminam coladas, uma vai acima e a outra abaixo."""
    fins = sorted((next(x for x in reversed(v) if x is not None), b) for b, v in g.series)
    if not fins:
        return {}
    faixa = (fins[-1][0] - min(fins[0][0], 0)) or 1
    pos = {b: "r" for _, b in fins}
    for (v0, b0), (v1, b1) in zip(fins, fins[1:]):
        if (v1 - v0) / faixa < 0.07:
            pos[b0] = "b" if pos[b0] == "r" else pos[b0]
            pos[b1] = "t"
    return pos


def _ultimo(vals: list) -> int:
    return max(i for i, x in enumerate(vals) if x is not None)


# ================================================================ Excel
def para_excel(v: Vista, tipo: str = "linha", extra=None) -> bytes:
    """`extra(wb)`: acrescenta abas próprias da vista antes de gravar."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    wb.remove(wb.active)
    branco, cinza = Font(color="FFFFFF", bold=True), PatternFill("solid", fgColor="3F4350")
    if v.tabela is not None:
        t: Tab = v.tabela
        banco_grupo = lambda i: t.bancos[i] if t.grupos and i < len(t.bancos) else None
        banco_coluna = lambda j: t.bancos[j] if not t.grupos and j < len(t.bancos) else None
        ws = wb.create_sheet("Tabela")
        ws.sheet_view.showGridLines = False
        ws.cell(1, 1, v.titulo).font = Font(bold=True, size=12)
        lin = 3
        if t.grupos:
            col = 2
            for i, (nome, n) in enumerate(t.grupos):
                if n > 1:
                    ws.merge_cells(start_row=lin, start_column=col, end_row=lin, end_column=col + n - 1)
                c = ws.cell(lin, col, nome)
                b = banco_grupo(i)
                c.fill, c.font, c.alignment = PatternFill("solid", fgColor=FUNDO[b] if b else "3F4350"), branco, Alignment(horizontal="center")
                col += n
            lin += 1
        c = ws.cell(lin, 1, t.canto)
        c.fill, c.font = cinza, branco
        for j, nome in enumerate(t.colunas):
            c = ws.cell(lin, 2 + j, nome)
            c.fill, c.font, c.alignment = cinza, branco, Alignment(horizontal="center")
            if banco_coluna(j):                                       # colunas que são bancos levam a cor do banco
                c.fill = PatternFill("solid", fgColor=FUNDO[banco_coluna(j)])
        cab = lin
        lin += 1
        largura_txt = 0
        for l in t.linhas:
            if l.estilo == "sep":
                ws.row_dimensions[lin].height = 6
                lin += 1
                continue
            recuo = {"recuo": 1, "pct": 2, "recuo2": 2}.get(l.estilo, 0)
            c = ws.cell(lin, 1, l.rotulo)
            c.alignment = Alignment(indent=recuo)
            fonte = Font(bold=l.estilo in ("forte", "grp"), color="5B616E" if l.estilo in ("pct", "mix") else "000000",
                         size=10 if l.estilo in ("pct", "mix") else 11)
            c.font = fonte
            for j, cel in enumerate(l.cels):
                x = ws.cell(lin, 2 + j, None if cel.v == "" else cel.v)
                x.number_format, x.font = FMT_XL[cel.f], fonte
                x.alignment = Alignment(horizontal="center", vertical="center", wrap_text=cel.f == "txt")
                if cel.tom is not None:
                    x.fill = PatternFill("solid", fgColor=tom_hex(cel.tom))
                if cel.f == "txt" and cel.v:
                    largura_txt = max(largura_txt, len(str(cel.v)))
            lin += 1
        ws.column_dimensions["A"].width = min(46, max(16, max((len(l.rotulo) for l in t.linhas), default=10) + 4))
        larg = min(44, largura_txt + 2) if largura_txt else max(9.5, max(len(c) for c in t.colunas) + 2)
        for j in range(len(t.colunas)):
            ws.column_dimensions[get_column_letter(2 + j)].width = larg
        if v.nota:
            n = ws.cell(lin + 1, 1, v.nota)
            n.font, n.alignment = Font(italic=True, color="6C717B", size=9), Alignment(wrap_text=True, vertical="top")
            ws.merge_cells(start_row=lin + 1, start_column=1, end_row=lin + 1, end_column=1 + len(t.colunas))
            ws.row_dimensions[lin + 1].height = 48
        ws.freeze_panes = ws.cell(cab + 1, 2)
        ws.page_setup.orientation, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 1, 1
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.print_options.horizontalCentered = True
    if v.graficos:
        _graficos_excel(wb, v, tipo)
    if extra:
        extra(wb)
    saida = io.BytesIO()
    wb.save(saida)
    return saida.getvalue()


def _graficos_excel(wb, v: Vista, tipo: str) -> None:
    from openpyxl.chart import BarChart, LineChart, Reference
    from openpyxl.chart.label import DataLabel, DataLabelList
    from openpyxl.chart.layout import Layout, ManualLayout
    from openpyxl.chart.shapes import GraphicalProperties
    from openpyxl.chart.text import RichText
    from openpyxl.drawing.line import LineProperties
    from openpyxl.drawing.spreadsheet_drawing import AbsoluteAnchor
    from openpyxl.drawing.text import CharacterProperties, Paragraph, ParagraphProperties
    from openpyxl.drawing.xdr import XDRPoint2D, XDRPositiveSize2D
    from openpyxl.styles import Font

    def fonte(tam: int, negrito: bool = False, cor: str = "16181D") -> RichText:
        cp = CharacterProperties(sz=tam * 100, b=negrito, solidFill=cor)
        return RichText(p=[Paragraph(pPr=ParagraphProperties(defRPr=cp), endParaRPr=cp)])

    wg = wb.create_sheet("Gráficos")
    wg.sheet_view.showGridLines = False
    wd = wb.create_sheet("Dados dos gráficos")
    wd.column_dimensions["A"].width = 12
    lin = 1
    grafs = [_recorte(g, tipo, len(v.graficos[:4])) for g in v.graficos[:4]]
    for g, (x, y, w, h) in zip(grafs, caixas(len(grafs), 0.3, 0.3, SLIDE_W, SLIDE_H)):
        pct = g.formato.startswith("pct")
        wd.cell(lin, 1, g.titulo).font = Font(bold=True)
        wd.cell(lin + 1, 1, "Trimestre").font = Font(bold=True)
        for j, (b, vals) in enumerate(g.series):
            wd.cell(lin + 1, 2 + j, quadros.CURTO[b]).font = Font(bold=True)
            for i, val in enumerate(vals):
                wd.cell(lin + 2 + i, 2 + j, val).number_format = FMT_XL[g.formato]
        for i, cat in enumerate(g.categorias):
            wd.cell(lin + 2 + i, 1, cat)
        n, k = len(g.categorias), len(g.series)
        ch = BarChart() if tipo == "barras" else LineChart()
        if tipo == "barras":
            ch.type, ch.grouping, ch.gapWidth, ch.overlap = "col", "clustered", 60, -10
        ch.add_data(Reference(wd, min_col=2, max_col=1 + k, min_row=lin + 1, max_row=lin + 1 + n), titles_from_data=True)
        ch.set_categories(Reference(wd, min_col=1, min_row=lin + 2, max_row=lin + 1 + n))
        ch.title, ch.style, ch.dispBlanksAs = g.titulo, 2, "gap"
        ch.title.tx.rich.p[0].pPr = ParagraphProperties(defRPr=CharacterProperties(sz=1200, b=True, solidFill="16181D"))
        ch.title.overlay = False
        ch.legend.position, ch.legend.txPr = "b", fonte(10, cor="5B616E")
        ch.x_axis.delete = ch.y_axis.delete = False
        ch.x_axis.txPr = ch.y_axis.txPr = fonte(9, cor="6C717B")
        ch.x_axis.graphicalProperties = GraphicalProperties(ln=LineProperties(solidFill="E3E5E9"))
        ch.y_axis.graphicalProperties = GraphicalProperties(ln=LineProperties(noFill=True))
        ch.y_axis.majorGridlines.spPr = GraphicalProperties(ln=LineProperties(solidFill="E3E5E9", w=6350))
        ch.y_axis.number_format = "0%" if pct else "#,##0"
        ch.y_axis.scaling.min = 0 if min((x for _, vs in g.series for x in vs if x is not None), default=0) >= 0 else None
        ch.layout = Layout(manualLayout=ManualLayout(x=0.02, y=0.12, w=0.9 if tipo != "barras" else 0.96, h=0.7, xMode="edge", yMode="edge"))
        pos = _posicoes(g)
        for s, (b, vals) in zip(ch.series, g.series):
            cor = LINHA[b].lstrip("#")
            if tipo == "barras":
                s.graphicalProperties.solidFill = cor
                s.graphicalProperties.line.noFill = True
                s.dLbls = DataLabelList(showVal=True, showSerName=False, showCatName=False, showLegendKey=False, showPercent=False, dLblPos="outEnd")
                s.dLbls.numFmt, s.dLbls.txPr = ("0.0%" if g.formato == "pct1" else "0%" if pct else "#,##0.0" if g.formato == "bi1" else "#,##0"), fonte(8, True, cor)
            else:
                s.smooth = False
                s.graphicalProperties.line.solidFill, s.graphicalProperties.line.width = cor, 22225
                s.marker.symbol, s.marker.size = "circle", 5
                s.marker.graphicalProperties = GraphicalProperties(solidFill=cor, ln=LineProperties(solidFill=cor))
                rot = DataLabel(idx=_ultimo(vals), dLblPos=pos.get(b, "r"), showVal=True, showSerName=False, showCatName=False,
                                showLegendKey=False, showPercent=False, txPr=fonte(9, negrito=True, cor=cor))
                s.dLbls = DataLabelList(dLbl=[rot], showVal=False, showSerName=False, showCatName=False, showLegendKey=False, showPercent=False)
        ch.anchor = AbsoluteAnchor(pos=XDRPoint2D(int(x * CM), int(y * CM)), ext=XDRPositiveSize2D(int(w * CM), int(h * CM)))
        ch.width, ch.height = w, h
        wg.add_chart(ch)
        lin += n + 4


# ================================================================ PowerPoint
def paginar(linhas: list[Linha], maximo: int) -> list[list[Linha]]:
    """Divide uma tabela longa em slides sem separar um bloco do seu título; bloco maior que o slide continua com o título repetido."""
    if not maximo or len(linhas) <= maximo:
        return [linhas]
    blocos: list[list[Linha]] = [[]]
    for l in linhas:
        if l.estilo == "grp" and blocos[-1]:
            blocos.append([])
        if l.estilo != "sep":
            blocos[-1].append(l)
    paginas: list[list[Linha]] = [[]]
    for bloco in blocos:
        titulo = bloco[0] if bloco[0].estilo == "grp" else None
        while len(bloco) > maximo:
            if paginas[-1]:
                paginas.append([])
            paginas[-1] += bloco[:maximo]
            bloco = ([Linha(f"{titulo.rotulo} (continuação)", estilo="grp")] if titulo else []) + bloco[maximo:]
        if paginas[-1] and len(paginas[-1]) + 1 + len(bloco) > maximo:
            paginas.append([])
        paginas[-1] += ([Linha("", estilo="sep")] if paginas[-1] else []) + bloco
    return paginas


def para_pptx(v: Vista, tipo: str = "linha") -> bytes:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Cm, Emu, Pt

    prs = Presentation()
    prs.slide_width, prs.slide_height = Cm(SLIDE_W), Cm(SLIDE_H)
    margem, topo, base = 0.9, 2.0, 1.5              # cm: laterais, área do título, área da nota
    tinta, cinza_txt = RGBColor(0x16, 0x18, 0x1D), RGBColor(0x5B, 0x61, 0x6E)

    def slide_com_titulo():
        s = prs.slides.add_slide(prs.slide_layouts[6])
        tb = s.shapes.add_textbox(Cm(margem), Cm(0.55), Cm(SLIDE_W - 2 * margem), Cm(1.1))
        p = tb.text_frame.paragraphs[0]
        p.text = v.titulo
        p.font.size, p.font.bold, p.font.color.rgb = Pt(18), True, tinta
        if v.nota:
            nb = s.shapes.add_textbox(Cm(margem), Cm(SLIDE_H - base + 0.15), Cm(SLIDE_W - 2 * margem), Cm(base - 0.3))
            nb.text_frame.word_wrap = True
            q = nb.text_frame.paragraphs[0]
            q.text = v.nota
            q.font.size, q.font.italic, q.font.color.rgb = Pt(7), True, RGBColor(0x6C, 0x71, 0x7B)
        return s

    area = (margem, topo, SLIDE_W - 2 * margem, SLIDE_H - topo - base)

    for linhas in paginar(v.tabela.linhas, v.linhas_por_slide) if v.tabela is not None else []:
        t: Tab = replace(v.tabela, linhas=linhas)
        s = slide_com_titulo()
        n_cab = 2 if t.grupos else 1
        n_lin, n_col = n_cab + len(t.linhas), 1 + len(t.colunas)
        x, y, w, h = area
        forma = s.shapes.add_table(n_lin, n_col, Cm(x), Cm(y), Cm(w), Cm(h))
        tab = forma.table
        # sem o estilo azul padrão do PowerPoint: "Sem estilo, sem grade"
        forma._element.graphic.graphicData.tbl.tblPr.find("{http://schemas.openxmlformats.org/drawingml/2006/main}tableStyleId").text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"
        tab.first_row = tab.horz_banding = False
        seps = sum(1 for l in t.linhas if l.estilo == "sep")
        alt = h / (n_lin - seps * 0.65)                                    # linha separadora tem 35% da altura
        pt = max(5.5, min(12.0, alt / 2.54 * 72 * 0.56))                   # corpo que cabe na altura da linha
        txt = any(c.f == "txt" and c.v for l in t.linhas for c in l.cels)
        maior = max([len(l.rotulo) + {"recuo": 2, "pct": 4, "recuo2": 4}.get(l.estilo, 0) for l in t.linhas] + [len(t.canto)])
        w1 = min(w * 0.34, max(w * 0.12, maior * pt * 0.52 / 72 * 2.54 + 0.3))
        larg_col = (w - w1) / (n_col - 1)
        if not txt:                                                        # o texto mais largo de uma coluna tem de caber sem quebrar
            mais_largo = max([len(c) for c in t.colunas] + [len(texto(c)) for l in t.linhas for c in l.cels])
            pt = max(5.0, min(pt, (larg_col - 0.14) / 2.54 * 72 / (mais_largo * 0.6)))
            w1 = min(w * 0.34, max(w * 0.12, maior * pt * 0.52 / 72 * 2.54 + 0.3))
        tab.columns[0].width = Cm(w1)
        for j in range(1, n_col):
            tab.columns[j].width = Emu(int(Cm(w - w1) / (n_col - 1)))
        def cel(i, j, s_, negrito=False, cor=tinta, alinh=PP_ALIGN.CENTER, fundo=None, tam=None, recuo=0):
            c = tab.cell(i, j)
            c.margin_left, c.margin_right, c.margin_top, c.margin_bottom = Cm(0.07), Cm(0.07), 0, 0
            c.vertical_anchor = MSO_ANCHOR.MIDDLE
            c.text_frame.word_wrap = txt
            p = c.text_frame.paragraphs[0]
            p.text, p.alignment = "\u00a0" * (3 * recuo) + s_, alinh
            p.font.size, p.font.bold, p.font.color.rgb = Pt(tam or pt), negrito, cor
            if not s_:                                                     # célula vazia: sem isto, a linha ganha a altura do corpo 18
                p._p.get_or_add_endParaRPr().set("sz", str(int((tam or pt) * 100)))
            if fundo:
                c.fill.solid()
                c.fill.fore_color.rgb = RGBColor.from_string(fundo)
            else:
                c.fill.background()
            return c

        branco = RGBColor(0xFF, 0xFF, 0xFF)
        i = 0
        if t.grupos:
            cel(0, 0, "", fundo=None)
            j = 1
            for g_i, (nome, n) in enumerate(t.grupos):
                b = t.bancos[g_i] if g_i < len(t.bancos) else None
                cel(0, j, nome, True, branco, PP_ALIGN.CENTER, FUNDO[b] if b else "3F4350")
                if n > 1:
                    tab.cell(0, j).merge(tab.cell(0, j + n - 1))
                j += n
            i = 1
        cel(i, 0, t.canto, True, branco, PP_ALIGN.LEFT, "3F4350")
        for j, nome in enumerate(t.colunas):
            b = t.bancos[j] if not t.grupos and j < len(t.bancos) else None
            cel(i, 1 + j, nome, True, branco, PP_ALIGN.CENTER, FUNDO[b] if b else "3F4350")
        for r in range(n_cab):
            tab.rows[r].height = Cm(alt)
        for k, l in enumerate(t.linhas):
            r = n_cab + k
            if l.estilo == "sep":
                tab.rows[r].height = Cm(alt * 0.35)
                for j in range(n_col):
                    cel(r, j, "", tam=1)
                continue
            tab.rows[r].height = Cm(alt)
            forte, fraco = l.estilo in ("forte", "grp"), l.estilo in ("pct", "mix")
            cel(r, 0, l.rotulo, forte, cinza_txt if fraco else tinta, PP_ALIGN.LEFT, tam=pt * (0.92 if fraco else 1),
                recuo={"recuo": 1, "pct": 2, "recuo2": 2}.get(l.estilo, 0))
            for j in range(1, n_col):
                c = l.cels[j - 1] if j - 1 < len(l.cels) else None
                cel(r, j, texto(c) if c is not None and c.v is not None else ("" if c is None or l.estilo == "grp" else t.vazio),
                    forte, cinza_txt if fraco else tinta, tam=pt * (0.92 if fraco else 1))

    if v.graficos:
        _graficos_pptx(slide_com_titulo(), v, tipo, area)
    saida = io.BytesIO()
    prs.save(saida)
    return saida.getvalue()


def _graficos_pptx(slide, v: Vista, tipo: str, area: tuple) -> None:
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_MARKER_STYLE, XL_TICK_LABEL_POSITION
    from pptx.util import Cm, Pt

    cinza, fio = RGBColor(0x6C, 0x71, 0x7B), RGBColor(0xE3, 0xE5, 0xE9)
    POS = {"r": XL_LABEL_POSITION.RIGHT, "t": XL_LABEL_POSITION.ABOVE, "b": XL_LABEL_POSITION.BELOW}
    grafs = [_recorte(g, tipo, len(v.graficos[:4])) for g in v.graficos[:4]]
    pequeno = len(grafs) > 2
    for g, (x, y, w, h) in zip(grafs, caixas(len(grafs), *area)):
        pct = g.formato.startswith("pct")
        dados = CategoryChartData(number_format="0.0%" if g.formato == "pct1" else "0%" if pct else "#,##0.0" if g.formato == "bi1" else "#,##0")
        dados.categories = g.categorias
        for b, vals in g.series:
            dados.add_series(quadros.CURTO[b], vals)
        ch = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED if tipo == "barras" else XL_CHART_TYPE.LINE_MARKERS,
                                    Cm(x), Cm(y), Cm(w), Cm(h), dados).chart
        ch.font.size = Pt(9 if pequeno else 10)
        ch.has_title = True
        ch.chart_title.text_frame.text = g.titulo
        tp = ch.chart_title.text_frame.paragraphs[0]
        tp.font.size, tp.font.bold = Pt(11 if pequeno else 13), True
        ch.chart_title.include_in_layout = False
        ch.has_legend = True
        ch.legend.position, ch.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
        ch.legend.font.size, ch.legend.font.color.rgb = Pt(9 if pequeno else 10), cinza
        ev, ec = ch.value_axis, ch.category_axis
        ev.has_major_gridlines = True
        ev.major_gridlines.format.line.color.rgb, ev.major_gridlines.format.line.width = fio, Pt(0.5)
        ev.format.line.fill.background()
        ev.tick_labels.font.size, ev.tick_labels.font.color.rgb = Pt(8 if pequeno else 9), cinza
        ev.tick_labels.number_format, ev.tick_labels.number_format_is_linked = ("0%" if pct else "#,##0"), False
        if min((val for _, vs in g.series for val in vs if val is not None), default=0) >= 0:
            ev.minimum_scale = 0
        ec.format.line.color.rgb = fio
        ec.tick_labels.font.size, ec.tick_labels.font.color.rgb = Pt(8 if pequeno else 9), cinza
        ec.tick_label_position = XL_TICK_LABEL_POSITION.LOW
        plot, pos = ch.plots[0], _posicoes(g)
        if tipo == "barras":
            plot.gap_width, plot.overlap = 60, -10
        for s, (b, vals) in zip(plot.series, g.series):
            cor = RGBColor.from_string(LINHA[b].lstrip("#"))
            if tipo == "barras":
                s.format.fill.solid()
                s.format.fill.fore_color.rgb = cor
                dl = s.data_labels                              # rótulo de cada barra na cor do banco, em negrito
                dl.show_value = True
                dl.number_format, dl.number_format_is_linked = dados.number_format, False
                dl.position = XL_LABEL_POSITION.OUTSIDE_END
                dl.font.size, dl.font.bold, dl.font.color.rgb = Pt(7 if pequeno else 8), True, cor
                continue
            s.smooth = False
            s.format.line.color.rgb, s.format.line.width = cor, Pt(1.75)
            s.marker.style, s.marker.size = XL_MARKER_STYLE.CIRCLE, 5
            s.marker.format.fill.solid()
            s.marker.format.fill.fore_color.rgb = cor
            s.marker.format.line.color.rgb = cor
            i = _ultimo(vals)
            rot = s.points[i].data_label                       # rótulo só no último ponto, no formato brasileiro
            rot.position = POS[pos.get(b, "r")]
            tf = rot.text_frame
            tf.text = mascara.fmt(vals[i], g.formato)
            tf.paragraphs[0].font.size, tf.paragraphs[0].font.bold = Pt(8 if pequeno else 9), True
            tf.paragraphs[0].font.color.rgb = cor


# ================================================================ painel de crédito (2×2)
# Os quatro quadros do painel (painel.py) em gráficos nativos: barras empilhadas com o total em cima, linhas com o banco
# em foco rotulado em todo ponto (caixa na cor do banco, número em branco) e os demais só no último trimestre.
# A troca de critério (Res. CMN 4.966) é a linha tracejada no PowerPoint e o asterisco no 1º trimestre do critério novo.

def _cats_painel(p) -> list[str]:
    return [t + ("*" if p.quebra is not None and i == p.quebra else "") for i, t in enumerate(p.tris)]


def _fmt_rotulo(m, casas: int | None = None) -> str:
    c = m.casas if casas is None else casas
    return ("0" if c == 0 else "0." + "0" * c) + ("%" if m.unidade == "%" else "")


def _nota_painel(p) -> str:
    from .painel import CORTE, nota
    extra = f" * Primeiro trimestre do critério da Res. 4.966 (a partir dele; até {CORTE}, critério anterior)." if p.quebra is not None else ""
    return nota(p) + extra


def painel_excel(p) -> bytes:
    """Aba 'Painel' com os quatro quadros e uma aba larga por métrica (banco na linha, trimestre na coluna, vazio = sem dado)."""
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, LineChart, Reference
    from openpyxl.chart.label import DataLabel, DataLabelList
    from openpyxl.chart.layout import Layout, ManualLayout
    from openpyxl.chart.shapes import GraphicalProperties
    from openpyxl.chart.text import RichText
    from openpyxl.drawing.line import LineProperties
    from openpyxl.drawing.spreadsheet_drawing import AbsoluteAnchor
    from openpyxl.drawing.text import CharacterProperties, Paragraph, ParagraphProperties
    from openpyxl.drawing.xdr import XDRPoint2D, XDRPositiveSize2D
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    from .painel import METRICAS, POR_CHAVE, definicoes, escala, titulo_quadro

    def fonte(tam: int, negrito: bool = False, cor: str = "16181D") -> RichText:
        cp = CharacterProperties(sz=tam * 100, b=negrito, solidFill=cor)
        return RichText(p=[Paragraph(pPr=ParagraphProperties(defRPr=cp), endParaRPr=cp)])

    wb = Workbook()
    wp = wb.active
    wp.title = "Painel"
    wp.sheet_view.showGridLines = False
    titulo = f"Painel de crédito – {p.tris[0]} a {p.tris[-1]}"
    wp.cell(1, 1, titulo).font = Font(bold=True, size=13)
    branco, cinza = Font(color="FFFFFF", bold=True), PatternFill("solid", fgColor="3F4350")
    defs = definicoes(p)
    cats = _cats_painel(p)
    abas = {}
    for m in METRICAS:                                   # uma aba por métrica, larga
        ws = wb.create_sheet(m.titulo.replace("/", "-").replace("–", "-")[:31])
        abas[m.chave] = ws
        ws.sheet_view.showGridLines = False
        ws.cell(1, 1, titulo_quadro(m)).font = Font(bold=True, size=12)
        ws.cell(3, 1, "Critério").font = Font(italic=True, color="5B616E")
        for j, t in enumerate(cats):
            c = ws.cell(3, 2 + j, p.criterio(j))
            c.font, c.alignment = Font(italic=True, color="5B616E", size=9), Alignment(horizontal="center", wrap_text=True)
            c = ws.cell(4, 2 + j, t)
            c.fill, c.font, c.alignment = cinza, branco, Alignment(horizontal="center")
        c = ws.cell(4, 1, "Banco")
        c.fill, c.font = cinza, branco
        lin = 5
        for b, vals in p.valores[m.chave].items():
            ws.cell(lin, 1, quadros.NOMES[b])
            for j, v in enumerate(vals):
                x = ws.cell(lin, 2 + j, v)                # None fica vazio: ausência não vira zero
                x.number_format, x.alignment = FMT_XL[m.formato], Alignment(horizontal="center")
            lin += 1
        if m.tipo == "empilhada":
            ws.cell(lin, 1, "Total").font = Font(bold=True)
            for j, v in enumerate(p.total(m.chave)):
                x = ws.cell(lin, 2 + j, v)
                x.number_format, x.font, x.alignment = FMT_XL[m.formato], Font(bold=True), Alignment(horizontal="center")
            lin += 1
        ws.row_dimensions[3].height = 26
        ws.column_dimensions["A"].width = 20
        for j in range(len(cats)):
            ws.column_dimensions[get_column_letter(2 + j)].width = 10.5
        for k, txt in enumerate([m.definicao] + [f"{quadros.NOMES[b]}: {m.composicao[b]}" for b in p.bancos if b in m.composicao]):
            c = ws.cell(lin + 1 + k, 1, txt)
            c.font = Font(italic=True, color="6C717B", size=9)
        ws.freeze_panes = "B5"

    def eixo_y(ch, m, vals):
        ch.y_axis.number_format = "0%" if m.unidade == "%" else "#,##0"
        lo, hi, d = escala(m, vals)
        ch.y_axis.scaling.min, ch.y_axis.scaling.max = lo, hi
        if d:
            ch.y_axis.majorUnit = d

    def estilo(ch, titulo_txt, legenda=True):
        ch.title, ch.style, ch.dispBlanksAs = titulo_txt, 2, "gap"
        ch.title.tx.rich.p[0].pPr = ParagraphProperties(defRPr=CharacterProperties(sz=1100, b=True, solidFill="16181D"))
        ch.title.overlay = False
        if legenda:
            ch.legend.position, ch.legend.txPr = "b", fonte(9, cor="5B616E")
        else:
            ch.legend = None
        ch.x_axis.delete = ch.y_axis.delete = False
        ch.x_axis.txPr = ch.y_axis.txPr = fonte(8, cor="6C717B")
        ch.x_axis.graphicalProperties = GraphicalProperties(ln=LineProperties(solidFill="E3E5E9"))
        ch.y_axis.graphicalProperties = GraphicalProperties(ln=LineProperties(noFill=True))
        ch.y_axis.majorGridlines.spPr = GraphicalProperties(ln=LineProperties(solidFill="E3E5E9", w=6350))
        ch.layout = Layout(manualLayout=ManualLayout(x=0.02, y=0.13, w=0.86, h=0.66 if legenda else 0.74, xMode="edge", yMode="edge"))

    def caixa_rotulo(cor, m, casas=None, idx=None, pos="t"):
        kw = dict(showVal=True, showSerName=False, showCatName=False, showLegendKey=False, showPercent=False,
                  numFmt=_fmt_rotulo(m, casas), spPr=GraphicalProperties(solidFill=cor), txPr=fonte(8, True, "FFFFFF"))
        return DataLabel(idx=idx, dLblPos=pos, **kw) if idx is not None else DataLabelList(dLblPos=pos, **kw)

    def ancorar(ch, x, y, w, h):
        ch.anchor = AbsoluteAnchor(pos=XDRPoint2D(int(x * CM), int(y * CM)), ext=XDRPositiveSize2D(int(w * CM), int(h * CM)))
        ch.width, ch.height = w, h
        wp.add_chart(ch)

    def linhas(m, x, y, w, h, titulo_txt, legenda=True):
        ws, ser = abas[m.chave], p.valores[m.chave]
        bancos = list(ser)
        ch = LineChart()
        for k, b in enumerate(bancos):
            vals = ser[b]
            if all(v is None for v in vals):
                continue
            ch.add_data(Reference(ws, min_col=1, max_col=1 + len(cats), min_row=5 + k, max_row=5 + k), from_rows=True, titles_from_data=True)
            s = ch.series[-1]
            cor = LINHA[b].lstrip("#")
            s.smooth = False
            s.graphicalProperties.line.solidFill = cor
            s.graphicalProperties.line.width = 34925 if b == p.foco else 19050
            s.marker.symbol, s.marker.size = "circle", 4
            s.marker.graphicalProperties = GraphicalProperties(solidFill=cor, ln=LineProperties(solidFill=cor))
            if b == p.foco:
                s.dLbls = caixa_rotulo(cor, m)
            else:
                ult = max(i for i, v in enumerate(vals) if v is not None)
                s.dLbls = DataLabelList(dLbl=[caixa_rotulo(cor, m, idx=ult, pos="r")], showVal=False, showSerName=False,
                                        showCatName=False, showLegendKey=False, showPercent=False)
        ch.set_categories(Reference(ws, min_col=2, max_col=1 + len(cats), min_row=4, max_row=4))
        estilo(ch, titulo_txt, legenda)
        eixo_y(ch, m, [v for vs in ser.values() for v in vs if v is not None])
        ancorar(ch, x, y, w, h)

    q = caixas(4, 0.3, 1.2, SLIDE_W, SLIDE_H - 1.2)
    # 1) carteira renegociada: barras empilhadas + total
    m = POR_CHAVE["renegociada"]
    ws, ser = abas["renegociada"], p.valores["renegociada"]
    bar = BarChart()
    bar.type, bar.grouping, bar.overlap, bar.gapWidth = "col", "stacked", 100, 55
    linhas_banco = list(ser)
    for k, b in enumerate(linhas_banco):
        if all(v is None for v in ser[b]):
            continue
        bar.add_data(Reference(ws, min_col=1, max_col=1 + len(cats), min_row=5 + k, max_row=5 + k), from_rows=True, titles_from_data=True)
        s = bar.series[-1]
        s.graphicalProperties.solidFill = LINHA[b].lstrip("#")
        s.graphicalProperties.line.noFill = True
        s.dLbls = DataLabelList(showVal=True, showSerName=False, showCatName=False, showLegendKey=False, showPercent=False,
                                dLblPos="ctr", numFmt="0", txPr=fonte(8, True, "FFFFFF"))
    bar.set_categories(Reference(ws, min_col=2, max_col=1 + len(cats), min_row=4, max_row=4))
    if len(p.series("renegociada")) > 1:
        tot = LineChart()                                # total sem linha, só o rótulo em cima da barra
        tot.add_data(Reference(ws, min_col=1, max_col=1 + len(cats), min_row=5 + len(linhas_banco), max_row=5 + len(linhas_banco)),
                     from_rows=True, titles_from_data=True)
        st = tot.series[0]
        st.graphicalProperties.line.noFill = True
        st.marker.symbol = "none"
        st.dLbls = DataLabelList(showVal=True, showSerName=False, showCatName=False, showLegendKey=False, showPercent=False,
                                 dLblPos="t", numFmt="0.0", txPr=fonte(9, True, "16181D"))
        tot.y_axis.axId = bar.y_axis.axId               # mesmo eixo das barras (sem eixo secundário)
        bar += tot
    estilo(bar, titulo_quadro(m))
    eixo_y(bar, m, [v for v in p.total("renegociada") if v is not None] or [0])
    ancorar(bar, *q[0])
    # 2) NPL: PF em cima, PMEs embaixo
    x, y, w, h = q[1]
    linhas(POR_CHAVE["npl90_pf"], x, y, w, h / 2 - 0.1, "NPL acima de 90 dias – PF (%)", legenda=False)
    linhas(POR_CHAVE["npl90_mpme"], x, y + h / 2 + 0.1, w, h / 2 - 0.1, "NPL acima de 90 dias – PMEs (%)")
    # 3) e 4)
    linhas(POR_CHAVE["cc_pb"], *q[2], titulo_quadro(POR_CHAVE["cc_pb"]))
    linhas(POR_CHAVE["cobertura_npl90"], *q[3], titulo_quadro(POR_CHAVE["cobertura_npl90"]))
    c = wp.cell(40, 1, _nota_painel(p))
    c.font, c.alignment = Font(italic=True, color="6C717B", size=9), Alignment(wrap_text=True, vertical="top")
    wp.merge_cells(start_row=40, start_column=1, end_row=40, end_column=22)
    wp.row_dimensions[40].height = 90
    saida = io.BytesIO()
    wb.save(saida)
    return saida.getvalue()


def painel_pptx(p) -> bytes:
    """Um slide 16:9 com os quatro quadros em gráficos nativos e a linha tracejada da troca de critério."""
    from lxml import etree
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.dml.fill import FillFormat
    from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_MARKER_STYLE, XL_TICK_LABEL_POSITION
    from pptx.enum.dml import MSO_LINE_DASH_STYLE
    from pptx.enum.shapes import MSO_CONNECTOR
    from pptx.oxml.ns import qn
    from pptx.util import Cm, Pt

    from .painel import NOTA_QUEBRA, POR_CHAVE, escala, rotulo, titulo_quadro

    prs = Presentation()
    prs.slide_width, prs.slide_height = Cm(SLIDE_W), Cm(SLIDE_H)
    s = prs.slides.add_slide(prs.slide_layouts[6])
    margem, topo, base = 0.9, 1.9, 1.7
    tinta, cinza, fio = RGBColor(0x16, 0x18, 0x1D), RGBColor(0x6C, 0x71, 0x7B), RGBColor(0xE3, 0xE5, 0xE9)
    branco = RGBColor(0xFF, 0xFF, 0xFF)
    tb = s.shapes.add_textbox(Cm(margem), Cm(0.5), Cm(SLIDE_W - 2 * margem), Cm(1.1))
    tp = tb.text_frame.paragraphs[0]
    tp.text = f"Painel de crédito – {p.tris[0]} a {p.tris[-1]}"
    tp.font.size, tp.font.bold, tp.font.color.rgb = Pt(18), True, tinta
    nb = s.shapes.add_textbox(Cm(margem), Cm(SLIDE_H - base + 0.1), Cm(SLIDE_W - 2 * margem), Cm(base - 0.2))
    nb.text_frame.word_wrap = True
    nq = nb.text_frame.paragraphs[0]
    nq.text = _nota_painel(p)
    nq.font.size, nq.font.italic, nq.font.color.rgb = Pt(6.5), True, cinza
    X0, Y0, LW, LH = 0.08, 0.16, 0.84, 0.62          # área interna do gráfico (fração), fixa para achar a posição da linha tracejada

    def layout_manual(ch, h_frac=LH):
        pa = ch._chartSpace.chart.plotArea
        for velho in pa.findall(qn("c:layout")):
            pa.remove(velho)
        lay = etree.SubElement(pa, qn("c:layout"))
        pa.insert(0, lay)
        ml = etree.SubElement(lay, qn("c:manualLayout"))
        for tag, val in (("layoutTarget", "inner"), ("xMode", "edge"), ("yMode", "edge"), ("x", X0), ("y", Y0), ("w", LW), ("h", h_frac)):
            etree.SubElement(ml, qn(f"c:{tag}")).set("val", str(val))
        for cb in ch._chartSpace.findall(".//" + qn("c:crossBetween")):
            cb.set("val", "between")

    def caixa(dl, cor):
        sp = dl._get_or_add_dLbl().get_or_add_spPr()
        f = FillFormat.from_fill_parent(sp)
        f.solid()
        f.fore_color.rgb = cor

    def quebra(x, y, w, h, h_frac=LH, texto=True):
        if p.quebra is None:
            return
        n = len(p.tris)
        xq = x + w * (X0 + LW * p.quebra / n)
        y1, y2 = y + h * Y0, y + h * (Y0 + h_frac)
        ln = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Cm(xq), Cm(y1), Cm(xq), Cm(y2))
        ln.line.color.rgb, ln.line.width, ln.line.dash_style = cinza, Pt(0.75), MSO_LINE_DASH_STYLE.DASH
        if texto:
            t = s.shapes.add_textbox(Cm(xq + 0.05), Cm(y1 - 0.05), Cm(3), Cm(0.5))
            r = t.text_frame.paragraphs[0]
            r.text = NOTA_QUEBRA
            r.font.size, r.font.color.rgb = Pt(7), cinza

    def base_grafico(tipo, dados, x, y, w, h, titulo_txt, legenda=True):
        ch = s.shapes.add_chart(tipo, Cm(x), Cm(y), Cm(w), Cm(h), dados).chart
        ch.font.size = Pt(8)
        ch.has_title = True
        ch.chart_title.text_frame.text = titulo_txt
        t = ch.chart_title.text_frame.paragraphs[0]
        t.font.size, t.font.bold = Pt(11), True
        ch.chart_title.include_in_layout = False
        ch.has_legend = legenda
        if legenda:
            ch.legend.position, ch.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
            ch.legend.font.size, ch.legend.font.color.rgb = Pt(8), cinza
        ev, ec = ch.value_axis, ch.category_axis
        ev.has_major_gridlines = True
        ev.major_gridlines.format.line.color.rgb, ev.major_gridlines.format.line.width = fio, Pt(0.5)
        ev.format.line.fill.background()
        ev.tick_labels.font.size, ev.tick_labels.font.color.rgb = Pt(7), cinza
        ec.format.line.color.rgb = fio
        ec.tick_labels.font.size, ec.tick_labels.font.color.rgb = Pt(7), cinza
        ec.tick_label_position = XL_TICK_LABEL_POSITION.LOW
        return ch

    def eixo(ch, m, vals):
        ev = ch.value_axis
        ev.tick_labels.number_format, ev.tick_labels.number_format_is_linked = ("0%" if m.unidade == "%" else "#,##0"), False
        lo, hi, d = escala(m, vals)
        ev.minimum_scale, ev.maximum_scale = lo, hi
        if d:
            ev.major_unit = d

    def linhas(m, x, y, w, h, titulo_txt, legenda=True, h_frac=LH, texto_quebra=True):
        ser = [(b, vs) for b, vs in p.series(m.chave)]
        if not ser:
            return
        dados = CategoryChartData(number_format=FMT_XL[m.formato])
        dados.categories = _cats_painel(p)
        for b, vs in ser:
            dados.add_series(quadros.NOMES[b], vs)
        ch = base_grafico(XL_CHART_TYPE.LINE_MARKERS, dados, x, y, w, h, titulo_txt, legenda)
        eixo(ch, m, [v for _, vs in ser for v in vs if v is not None])
        for sr, (b, vs) in zip(ch.plots[0].series, ser):
            cor = RGBColor.from_string(LINHA[b].lstrip("#"))
            sr.smooth = False
            sr.format.line.color.rgb, sr.format.line.width = cor, Pt(2.5 if b == p.foco else 1.5)
            sr.marker.style, sr.marker.size = XL_MARKER_STYLE.CIRCLE, 4
            sr.marker.format.fill.solid()
            sr.marker.format.fill.fore_color.rgb = cor
            sr.marker.format.line.color.rgb = cor
            idxs = [i for i, v in enumerate(vs) if v is not None]
            for i in (idxs if b == p.foco else idxs[-1:]):
                dl = sr.points[i].data_label
                dl.position = XL_LABEL_POSITION.ABOVE if b == p.foco else XL_LABEL_POSITION.RIGHT
                dl.text_frame.text = rotulo(m, vs[i])
                f = dl.text_frame.paragraphs[0].font
                f.size, f.bold, f.color.rgb = Pt(7), True, branco
                caixa(dl, cor)
        layout_manual(ch, h_frac)
        quebra(x, y, w, h, h_frac, texto_quebra)

    area = (margem, topo, SLIDE_W - 2 * margem, SLIDE_H - topo - base)
    q = caixas(4, *area, vao=0.5)
    # 1) carteira renegociada
    m = POR_CHAVE["renegociada"]
    ser = p.series("renegociada")
    if ser:
        dados = CategoryChartData(number_format="#,##0.0")
        dados.categories = _cats_painel(p)
        for b, vs in ser:
            dados.add_series(quadros.NOMES[b], vs)
        tot = p.total("renegociada")
        com_total = len(ser) > 1
        if com_total:
            dados.add_series("Total", [0 if t is not None else None for t in tot])
        x, y, w, h = q[0]
        ch = base_grafico(XL_CHART_TYPE.COLUMN_STACKED, dados, x, y, w, h, titulo_quadro(m))
        eixo(ch, m, [t for t in tot if t is not None] or [v for _, vs in ser for v in vs if v is not None])
        plot = ch.plots[0]
        plot.gap_width, plot.overlap = 55, 100
        for sr, (b, vs) in zip(plot.series, ser):
            cor = RGBColor.from_string(LINHA[b].lstrip("#"))
            sr.format.fill.solid()
            sr.format.fill.fore_color.rgb = cor
            dl = sr.data_labels
            dl.show_value, dl.number_format, dl.number_format_is_linked = True, "0", False
            dl.position = XL_LABEL_POSITION.CENTER
            dl.font.size, dl.font.bold, dl.font.color.rgb = Pt(7), True, branco
        if com_total:                                   # série vazia no topo da pilha: o rótulo dela é o total
            st = plot.series[len(ser)]
            st.format.fill.background()
            for i, t in enumerate(tot):
                if t is None:
                    continue
                dl = st.points[i].data_label
                dl.position = XL_LABEL_POSITION.INSIDE_BASE
                dl.text_frame.text = rotulo(m, t, 1)
                f = dl.text_frame.paragraphs[0].font
                f.size, f.bold, f.color.rgb = Pt(8), True, tinta
            leg = ch.legend._element                     # tira "Total" da legenda
            le = etree.SubElement(leg, qn("c:legendEntry"))
            etree.SubElement(le, qn("c:idx")).set("val", str(len(ser)))
            etree.SubElement(le, qn("c:delete")).set("val", "1")
            leg.remove(le)
            leg.insert(1, le)
        layout_manual(ch)
        quebra(x, y, w, h)
    # 2) NPL: PF em cima, PMEs embaixo, no mesmo quadro
    x, y, w, h = q[1]
    linhas(POR_CHAVE["npl90_pf"], x, y, w, h / 2, "NPL acima de 90 dias – PF (%)", legenda=False, h_frac=0.66)
    linhas(POR_CHAVE["npl90_mpme"], x, y + h / 2, w, h / 2, "NPL acima de 90 dias – PMEs (%)", h_frac=0.5, texto_quebra=False)
    # 3) e 4)
    linhas(POR_CHAVE["cc_pb"], *q[2], titulo_quadro(POR_CHAVE["cc_pb"]))
    linhas(POR_CHAVE["cobertura_npl90"], *q[3], titulo_quadro(POR_CHAVE["cobertura_npl90"]))
    saida = io.BytesIO()
    prs.save(saida)
    return saida.getvalue()

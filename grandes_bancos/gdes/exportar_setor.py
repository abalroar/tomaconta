"""Excel das vistas de setor (vistas_setor.py): os mesmos quadros da tela em gráficos nativos, editáveis. O PowerPoint está em slides_setor.py."""
from __future__ import annotations

import io

from .exportar import CM, FMT_XL, SLIDE_W, para_excel
from .slides_setor import categorias, escala, formato_eixo, nota, topo_do
from .vistas import Tab, Vista
from .vistas_setor import PALETA, Pagina, Quadro

FMT = FMT_XL | {"bi1": "#,##0.0", "pct1": "0.0%", "pct0": "0%"}
TINTA, CINZA, FIO = "141414", "6C717B", "E3E5E9"


def _hex(cor: str) -> str:
    return PALETA[cor][0].lstrip("#")


def _rotulo(cor: str) -> str:
    return PALETA[cor][2].lstrip("#")


def _pequena(v: float | None, topo: float) -> bool:
    return v is None or topo <= 0 or v / topo < .045


def _grade(n: int, por_folha: int) -> tuple[int, int]:
    """(colunas, linhas) de uma folha: um ou dois lado a lado; oito em 4 × 2."""
    k = min(n, por_folha) if por_folha <= 2 else por_folha
    return (k, 1) if k <= 2 else (4, 2)


def _caixas(n: int, por_folha: int, x0: float, y0: float, w: float, h: float, vao: float = .5) -> list[tuple]:
    c, l = _grade(n, por_folha)
    ww, hh = (w - vao * (c - 1)) / c, (h - vao * (l - 1)) / l
    if l == 1:
        return [(x0 + (ww + vao) * i, y0, ww, hh) for i in range(c)]
    # pares na mesma coluna: exposição em cima, problemáticos embaixo
    return [(x0 + (ww + vao) * (i // 2), y0 + (hh + vao) * (i % 2), ww, hh) for i in range(c * l)]


# ================================================================ Excel
def _abas_excel(wb, p: Pagina) -> None:
    from openpyxl.chart import BarChart, LineChart, Reference
    from openpyxl.chart.label import DataLabel, DataLabelList
    from openpyxl.chart.layout import Layout, ManualLayout
    from openpyxl.chart.series import DataPoint
    from openpyxl.chart.shapes import GraphicalProperties
    from openpyxl.chart.text import RichText
    from openpyxl.drawing.line import LineProperties
    from openpyxl.drawing.spreadsheet_drawing import AbsoluteAnchor
    from openpyxl.drawing.text import CharacterProperties, Paragraph, ParagraphProperties
    from openpyxl.drawing.xdr import XDRPoint2D, XDRPositiveSize2D
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter

    def fonte(tam: float, negrito: bool = False, cor: str = TINTA) -> RichText:
        cp = CharacterProperties(sz=int(tam * 100), b=negrito, solidFill=cor)
        return RichText(p=[Paragraph(pPr=ParagraphProperties(defRPr=cp), endParaRPr=cp)])

    so_valor = dict(showSerName=False, showCatName=False, showLegendKey=False, showPercent=False)
    wg, wd = wb.create_sheet("Gráficos", 0), wb.create_sheet("Dados dos gráficos")
    wg.sheet_view.showGridLines = False
    wg.cell(1, 1, p.titulo).font = Font(bold=True, size=13)
    for i, k in enumerate(p.kpis):
        wg.cell(2, 1 + 4 * i, k.rotulo).font = Font(size=9, color=CINZA)
        wg.cell(3, 1 + 4 * i, k.valor).font = Font(bold=True, size=14)
        wg.cell(4, 1 + 4 * i, k.detalhe).font = Font(size=9, color=CINZA)
    topo_cm = 2.6 if p.kpis else 1.2
    folhas = [p.quadros[i:i + p.por_slide] for i in range(0, len(p.quadros), p.por_slide)]
    altura = 11.5 if p.por_slide <= 2 else 13.5
    lin = 1
    for f, qs in enumerate(folhas):
        for q, (x, y, w, h) in zip(qs, _caixas(len(qs), p.por_slide, .3, topo_cm + f * (altura + .6), SLIDE_W, altura)):
            n, k, cats = len(q.cats), len(q.series), categorias(q)
            wd.cell(lin, 1, q.titulo).font = Font(bold=True)
            for j, s in enumerate(q.series):
                wd.cell(lin + 1, 2 + j, s.nome).font = Font(bold=True)
                for i, v in enumerate(s.vals):
                    wd.cell(lin + 2 + i, 2 + j, v).number_format = FMT[q.formato]
            if q.totais:
                wd.cell(lin + 1, 2 + k, "Total").font = Font(bold=True)
                for i, v in enumerate(q.totais):
                    wd.cell(lin + 2 + i, 2 + k, v).number_format = FMT[q.formato]
            for i, c in enumerate(cats):
                wd.cell(lin + 2 + i, 1, c).alignment = Alignment(wrap_text=True)
            ch = LineChart() if q.tipo == "linhas" else BarChart()
            if q.tipo != "linhas":
                ch.type = "bar" if q.tipo == "barras" else "col"
                ch.grouping, ch.overlap, ch.gapWidth = ("stacked", 100, 45) if q.tipo == "pilha" else ("clustered", 0, 45)
            ch.add_data(Reference(wd, min_col=2, max_col=1 + k, min_row=lin + 1, max_row=lin + 1 + n), titles_from_data=True)
            ch.set_categories(Reference(wd, min_col=1, min_row=lin + 2, max_row=lin + 1 + n))
            topo, mini = topo_do(q), p.por_slide > 2
            for s, dado in zip(ch.series, q.series):
                cor = _hex(dado.cor)
                if q.tipo == "linhas":
                    s.smooth = False
                    s.graphicalProperties.line.solidFill, s.graphicalProperties.line.width = cor, 25400
                    s.marker.symbol, s.marker.size = "circle", 6
                    s.marker.graphicalProperties = GraphicalProperties(solidFill=cor, ln=LineProperties(solidFill="FFFFFF"))
                    ult = max((i for i, v in enumerate(dado.vals) if v is not None), default=None)
                    if ult is not None:
                        s.dLbls = DataLabelList(dLbl=[DataLabel(idx=ult, dLblPos="r", showVal=True, numFmt=FMT[q.formato], txPr=fonte(9, True), **so_valor)],
                                                showVal=False, **so_valor)
                    continue
                s.graphicalProperties.solidFill = cor
                s.graphicalProperties.line.solidFill = "FFFFFF"
                if q.tipo == "pilha":
                    fora = [DataLabel(idx=i, showVal=False, **so_valor) for i, v in enumerate(dado.vals) if _pequena(v, topo)]
                    s.dLbls = DataLabelList(dLbl=fora, showVal=True, dLblPos="ctr", numFmt=FMT[q.formato], txPr=fonte(8, True, _rotulo(dado.cor)), **so_valor)
                else:
                    s.dLbls = DataLabelList(showVal=True, dLblPos="outEnd", numFmt=FMT[q.formato], txPr=fonte(7 if mini else 9, True), **so_valor)
                    if q.ultimo_forte:
                        pt = DataPoint(idx=n - 1)
                        pt.graphicalProperties = GraphicalProperties(solidFill=TINTA)
                        s.dPt.append(pt)
            if q.totais and q.tipo == "pilha":               # total: linha invisível no mesmo eixo, só com o rótulo em cima
                t = LineChart()
                t.add_data(Reference(wd, min_col=2 + k, min_row=lin + 1, max_row=lin + 1 + n), titles_from_data=True)
                t.series[0].graphicalProperties.line.noFill = True
                t.series[0].marker.symbol = "none"
                t.series[0].dLbls = DataLabelList(showVal=True, dLblPos="t", numFmt=FMT[q.formato], txPr=fonte(9, True), **so_valor)
                t.y_axis.axId = ch.y_axis.axId
                ch += t
            ch.title, ch.style, ch.dispBlanksAs = q.titulo, 2, "gap"
            ch.title.tx.rich.p[0].pPr = ParagraphProperties(defRPr=CharacterProperties(sz=900 if mini else 1100, b=True, solidFill=TINTA))
            ch.title.overlay = False
            if k > 1:
                from openpyxl.chart.legend import LegendEntry
                ch.legend.position, ch.legend.txPr = "b", fonte(9, cor="5B616E")
                if q.totais:
                    ch.legend.legendEntry = [LegendEntry(idx=k, delete=True)]
            else:
                ch.legend = None
            ch.x_axis.delete = False
            ch.y_axis.delete = q.tipo in ("colunas", "barras")
            ch.x_axis.txPr = ch.y_axis.txPr = fonte(7 if mini else 9, cor=CINZA)
            ch.x_axis.graphicalProperties = GraphicalProperties(ln=LineProperties(solidFill=FIO))
            ch.y_axis.graphicalProperties = GraphicalProperties(ln=LineProperties(noFill=True))
            if q.tipo in ("colunas", "barras"):
                ch.y_axis.majorGridlines = None
            else:
                ch.y_axis.majorGridlines.spPr = GraphicalProperties(ln=LineProperties(solidFill=FIO, w=6350))
            ch.y_axis.number_format = formato_eixo(q)
            ch.y_axis.scaling.min = 0
            ch.y_axis.scaling.max, ch.y_axis.majorUnit = escala(q)
            if q.tipo == "barras":
                ch.x_axis.scaling.orientation = "maxMin"     # maior no alto
            ch.layout = Layout(manualLayout=ManualLayout(x=.03, y=.14, w=.93, h=.6 if k > 1 else .68, xMode="edge", yMode="edge"))
            ch.anchor = AbsoluteAnchor(pos=XDRPoint2D(int(x * CM), int(y * CM)), ext=XDRPositiveSize2D(int(w * CM), int(h * CM)))
            ch.width, ch.height = w, h
            wg.add_chart(ch)
            if nota(q):
                wd.cell(lin + 2 + n, 1, nota(q)).font = Font(italic=True, size=9, color=CINZA)
            lin += n + 5
    wd.column_dimensions["A"].width = 18
    for j in range(2, 10):
        wd.column_dimensions[get_column_letter(j)].width = 22
    textos = list(dict.fromkeys(nota(q) for q in p.quadros if nota(q)))
    fim = int((topo_cm + len(folhas) * (altura + .6)) / .53) + 1
    for i, t in enumerate(textos[:4] + ([p.nota] if p.nota else []) + p.avisos):
        wg.cell(fim + i, 1, t).font = Font(italic=True, size=9, color=CINZA)


def excel(p: Pagina, extras: list[tuple[str, str, Tab]] = ()) -> bytes:
    """Aba Gráficos (nativos), aba Tabela, tabelas extras e os dados de cada gráfico."""
    def extra(wb):
        if p.quadros:
            _abas_excel(wb, p)
        for nome, _, t in extras:
            _aba_tabela(wb, nome, t)
    return para_excel(Vista(p.chave, p.titulo, p.tabela, nota=p.rodape), extra=extra)


def _aba_tabela(wb, nome: str, t: Tab) -> None:
    """Copia a aba 'Tabela' que para_excel monta, para as tabelas extras saírem com o mesmo desenho."""
    from copy import copy

    from openpyxl import load_workbook
    origem = load_workbook(io.BytesIO(para_excel(Vista("t", nome, t))))["Tabela"]
    ws = wb.create_sheet(nome[:31])
    ws.sheet_view.showGridLines = False
    for linha in origem.iter_rows():
        for c in linha:
            if c.value is None and not c.has_style:
                continue
            d = ws.cell(c.row, c.column, c.value)
            d.font, d.fill, d.alignment, d.number_format = copy(c.font), copy(c.fill), copy(c.alignment), c.number_format
    for k, x in origem.column_dimensions.items():
        ws.column_dimensions[k].width = x.width

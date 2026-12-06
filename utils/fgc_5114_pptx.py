"""Apresentação executiva da Res. 5.114 em PowerPoint: três slides, objetos nativos do Office.

Calibri, uma mensagem por slide no título, tabelas e gráficos editáveis (nada de imagem).
Períodos nas colunas e séries temporais em linha, como nos demais entregáveis do app.
"""
from __future__ import annotations

from io import BytesIO

import pandas as pd
from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData, XyChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_MARKER_STYLE, XL_LABEL_POSITION
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

from utils import fgc_5114 as F

FONTE = "Calibri"
TINTA = RGBColor(0x1D, 0x27, 0x33)
TEXTO = RGBColor(0x3A, 0x46, 0x51)
SUAVE = RGBColor(0x66, 0x73, 0x7F)
REGUA = RGBColor(0xD9, 0xDE, 0xE3)
FUNDO = RGBColor(0xF5, 0xF7, 0xF9)
ALERTA = RGBColor(0xB3, 0x26, 0x1E)
ATENCAO = RGBColor(0xA1, 0x5C, 0x00)
NEUTRO = RGBColor(0x9A, 0xA5, 0xAE)
AZUL = RGBColor(0x1F, 0x6F, 0xC5)
BRANCO = RGBColor(0xFF, 0xFF, 0xFF)

LARGURA, ALTURA = Inches(13.333), Inches(7.5)
MARGEM = Inches(0.6)


def _bi(v) -> str:
    return "—" if v is None or pd.isna(v) else f"{v / 1e9:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _vezes(v) -> str:
    return "—" if v is None or pd.isna(v) else f"{v:.1f}×".replace(".", ",")


def _pct(v) -> str:
    return "—" if v is None or pd.isna(v) else f"{v * 100:.0f}%"


def _lista(itens: list[str]) -> str:
    return itens[0] if len(itens) == 1 else ", ".join(itens[:-1]) + " e " + itens[-1]


def _grupo(texto: str) -> str:
    return texto.split(" (")[0]


# -----------------------------------------------------------------------------
# Primitivas
# -----------------------------------------------------------------------------


def _texto(slide, x, y, w, h, texto, *, tamanho=12, cor=TEXTO, negrito=False, alinhar=PP_ALIGN.LEFT,
           ancora=MSO_ANCHOR.TOP):
    caixa = slide.shapes.add_textbox(x, y, w, h)
    quadro = caixa.text_frame
    quadro.word_wrap = True
    quadro.margin_left = quadro.margin_right = quadro.margin_top = quadro.margin_bottom = 0
    quadro.vertical_anchor = ancora
    linhas = texto if isinstance(texto, list) else [texto]
    for i, linha in enumerate(linhas):
        p = quadro.paragraphs[0] if i == 0 else quadro.add_paragraph()
        p.alignment = alinhar
        partes = linha if isinstance(linha, list) else [(linha, {})]
        for conteudo, estilo in partes:
            run = p.add_run()
            run.text = conteudo
            f = run.font
            f.name = FONTE
            f.size = Pt(estilo.get("tamanho", tamanho))
            f.bold = estilo.get("negrito", negrito)
            f.color.rgb = estilo.get("cor", cor)
            if estilo.get("sobrescrito"):
                run._r.get_or_add_rPr().set("baseline", "30000")
        if i:
            p.space_before = Pt(6)
    return caixa


def _regua(slide, x, y, w, cor=REGUA, espessura=0.75):
    linha = slide.shapes.add_connector(1, x, y, x + w, y)
    linha.line.color.rgb = cor
    linha.line.width = Pt(espessura)
    return linha


def _moldura(slide, titulo: str, kicker: str, nota: str, pagina: int) -> None:
    _texto(slide, MARGEM, Inches(0.45), Inches(10), Inches(0.3), kicker, tamanho=11, cor=SUAVE)
    _texto(slide, MARGEM, Inches(0.75), Inches(12.1), Inches(1.1), titulo, tamanho=26, cor=TINTA, negrito=True)
    _regua(slide, MARGEM, Inches(6.85), LARGURA - 2 * MARGEM)
    _texto(slide, MARGEM, Inches(6.95), Inches(11.4), Inches(0.35), nota, tamanho=9, cor=SUAVE)
    _texto(slide, LARGURA - MARGEM - Inches(0.6), Inches(6.95), Inches(0.6), Inches(0.3), str(pagina),
           tamanho=9, cor=SUAVE, alinhar=PP_ALIGN.RIGHT)


def _celula(celula, texto, *, negrito=False, cor=TEXTO, alinhar=PP_ALIGN.RIGHT, tamanho=12, fundo=None,
            sobrescrito: str = ""):
    celula.text = ""
    quadro = celula.text_frame
    quadro.word_wrap = False
    celula.margin_left = celula.margin_right = Inches(0.08)
    celula.margin_top = celula.margin_bottom = Inches(0.04)
    celula.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = quadro.paragraphs[0]
    p.alignment = alinhar
    run = p.add_run()
    run.text = texto
    run.font.name = FONTE
    run.font.size = Pt(tamanho)
    run.font.bold = negrito
    run.font.color.rgb = cor
    if sobrescrito:
        extra = p.add_run()
        extra.text = sobrescrito
        extra.font.name = FONTE
        extra.font.size = Pt(tamanho - 2)
        extra.font.color.rgb = SUAVE
        extra._r.get_or_add_rPr().set("baseline", "30000")
    if fundo is None:
        celula.fill.background()
    else:
        celula.fill.solid()
        celula.fill.fore_color.rgb = fundo


def _tabela_limpa(tabela) -> None:
    """Tira o estilo padrão do Office: sem faixas, só réguas horizontais finas."""
    tbl = tabela._tbl
    tbl_pr = tbl.tblPr
    tbl_pr.set("firstRow", "0")
    tbl_pr.set("bandRow", "0")
    estilo = tbl_pr.find(qn("a:tableStyleId"))
    if estilo is None:
        estilo = etree.SubElement(tbl_pr, qn("a:tableStyleId"))
    estilo.text = "{5940675A-B579-460E-94D1-54222C63F5DA}"  # "No Style, Table Grid"
    for i, linha in enumerate(tabela.rows):
        for celula in linha.cells:
            tc_pr = celula._tc.get_or_add_tcPr()
            for borda in ("a:lnL", "a:lnR", "a:lnT", "a:lnB"):
                existente = tc_pr.find(qn(borda))
                if existente is not None:
                    tc_pr.remove(existente)
            for borda in ("a:lnL", "a:lnR", "a:lnT", "a:lnB"):
                ln = etree.SubElement(tc_pr, qn(borda))
                visivel = borda == "a:lnB" or (borda == "a:lnT" and i == 0)
                ln.set("w", str(Pt(1.0 if (i == 0 and borda == "a:lnB") else .5)) if visivel else "0")
                if visivel:
                    solido = etree.SubElement(ln, qn("a:solidFill"))
                    cor = etree.SubElement(solido, qn("a:srgbClr"))
                    cor.set("val", "C9D1D8" if i == 0 else "E6EAEE")
                else:
                    etree.SubElement(ln, qn("a:noFill"))


def _fonte_grafico(grafico, tamanho=11) -> None:
    grafico.font.name = FONTE
    grafico.font.size = Pt(tamanho)
    grafico.font.color.rgb = SUAVE


def _eixo_discreto(eixo, *, grade=False) -> None:
    eixo.format.line.color.rgb = REGUA
    eixo.has_major_gridlines = grade
    if grade:
        eixo.major_gridlines.format.line.color.rgb = RGBColor(0xED, 0xF0, 0xF2)
        eixo.major_gridlines.format.line.width = Pt(.5)
    eixo.tick_labels.font.size = Pt(10)
    eixo.tick_labels.font.color.rgb = SUAVE
    eixo.tick_labels.font.name = FONTE


def _titulo_eixo(eixo, texto: str) -> None:
    eixo.has_title = True
    quadro = eixo.axis_title.text_frame
    quadro.text = texto
    run = quadro.paragraphs[0].runs[0]
    run.font.size = Pt(10)
    run.font.bold = False
    run.font.name = FONTE
    run.font.color.rgb = SUAVE


# -----------------------------------------------------------------------------
# Slides
# -----------------------------------------------------------------------------


def _slide_conclusao(prs, posicao: pd.DataFrame, cenario: str, data_base: str, kicker: str) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    st_col, ma_col = f"status_{cenario}", f"ma_{cenario}"
    grupos = posicao[st_col].map(_grupo)
    desenq = posicao[grupos == "Desenquadrado"].sort_values(ma_col, ascending=False)
    monitorar = posicao[grupos == "Monitorar"]
    total = desenq[ma_col].sum()
    rot = F.rotulo(data_base)
    if desenq.empty:
        titulo = f"Nenhuma das {len(posicao)} instituições acompanhadas está desenquadrada em {rot}"
    else:
        verbo = "está desenquadrada" if len(desenq) == 1 else "estão desenquadradas"
        titulo = (f"{_lista(desenq.nome.tolist())} {verbo} em {rot} e "
                  f"{'precisa' if len(desenq) == 1 else 'precisam'} reservar R$ {_bi(total)} bi em títulos públicos")

    # Números-chave à esquerda.
    kpis = [(f"{len(desenq)} de {len(posicao)}", "instituições desenquadradas", ALERTA if len(desenq) else TINTA),
            (f"R$ {_bi(total)} bi", "montante a alocar em títulos públicos (MA TPF)", TINTA)]
    if len(monitorar):
        kpis.append((str(len(monitorar)), "acionam o gatilho I, ainda sem valor a alocar", ATENCAO))
    else:
        estimados = int((desenq.vr_origem == "estimado").sum())
        kpis.append((f"{estimados} de {len(desenq)}", "desenquadradas com VR estimado (sem 4010)", TINTA))
    y = Inches(2.15)
    for valor, rotulo, cor in kpis:
        _texto(slide, MARGEM, y, Inches(3.6), Inches(0.6), valor, tamanho=34, cor=cor, negrito=False)
        _texto(slide, MARGEM, y + Inches(0.62), Inches(3.6), Inches(0.5), rotulo, tamanho=12, cor=SUAVE)
        y += Inches(1.45)
    _regua(slide, Inches(4.55), Inches(2.15), Inches(0), cor=REGUA)

    # Tabela: desenquadradas e as mais próximas do limite.
    ordem = posicao.sort_values([ma_col, "vr_cr"], ascending=[False, False]).head(8)
    cab = ["Instituição", "VR", "VR/PLA", "VR/CR", "MA TPF", "Status"]
    x, w = Inches(4.9), Inches(7.83)
    larguras = [2.25, 1.05, 1.0, 1.0, 1.08, 1.45]
    forma = slide.shapes.add_table(len(ordem) + 1, len(cab), x, Inches(2.1), w, Inches(0.36) * (len(ordem) + 1))
    tabela = forma.table
    for j, larg in enumerate(larguras):
        tabela.columns[j].width = Inches(larg)
    for j, c in enumerate(cab):
        _celula(tabela.cell(0, j), c, cor=SUAVE, tamanho=11,
                alinhar=PP_ALIGN.LEFT if j in (0, 5) else PP_ALIGN.RIGHT)
    for i, (_, r) in enumerate(ordem.iterrows(), start=1):
        grupo = _grupo(r[st_col])
        cor_status = {"Desenquadrado": ALERTA, "Monitorar": ATENCAO}.get(grupo, SUAVE)
        valores = [r.nome, _bi(r.vr), _vezes(r.vr_pla), _pct(r.vr_cr), _bi(r[ma_col]) if r[ma_col] > 0 else "—", grupo]
        for j, v in enumerate(valores):
            negrito = (j == 0 and grupo != "Enquadrado") or (j == 2 and r.vr_pla > 6) or (j == 3 and r.vr_cr > .8)
            _celula(tabela.cell(i, j), v, negrito=negrito, cor=cor_status if j == 5 else (TINTA if j == 0 else TEXTO),
                    alinhar=PP_ALIGN.LEFT if j in (0, 5) else PP_ALIGN.RIGHT,
                    sobrescrito="e" if j == 1 and r.vr_origem == "estimado" else "")
    _tabela_limpa(tabela)
    _texto(slide, x, Inches(2.1) + Inches(0.36) * (len(ordem) + 1) + Inches(0.12), w, Inches(0.3),
           "R$ bi. Em negrito, razões acima do limite do gatilho I. Sobrescrito e: VR estimado pelo IF.data.", tamanho=10, cor=SUAVE)

    nota = ("Desenquadra quem tem VR (depósitos e letras garantidos pelo FGC) acima de 6× o patrimônio (PLA) e acima de "
            "80% da captação relevante (CR). Fonte: BCB, IF.data e balancete 4010; cálculo do Toma Conta.")
    _moldura(slide, titulo, kicker, nota, 1)


def _so_marcadores(grafico, sem_legenda: list[int]) -> None:
    """Dispersão sem linhas entre pontos e sem as réguas de limite na legenda."""
    area = grafico._chartSpace.chart.plotArea
    estilo = area.find(qn("c:scatterChart")).find(qn("c:scatterStyle"))
    estilo.set("val", "marker")
    legenda = grafico._chartSpace.chart.find(qn("c:legend"))
    for idx in sem_legenda:
        entrada = etree.SubElement(legenda, qn("c:legendEntry"))
        etree.SubElement(entrada, qn("c:idx")).set("val", str(idx))
        etree.SubElement(entrada, qn("c:delete")).set("val", "1")
        legenda.remove(entrada)
        legenda.insert(1, entrada)


def _slide_dispersao(prs, posicao: pd.DataFrame, cenario: str, data_base: str, kicker: str) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    st_col = f"status_{cenario}"
    quadro = posicao.dropna(subset=["vr_pla", "vr_cr"]).copy()
    quadro = quadro[(quadro.vr_pla > 0) & (quadro.vr_cr > 0)]
    quadro["grupo"] = quadro[st_col].map(_grupo)
    acima_pla = int((quadro.vr_pla > 6).sum())
    gatilho = int(quadro.grupo.isin(["Desenquadrado", "Monitorar"]).sum())
    titulo = (f"{acima_pla} instituições têm VR acima de 6× o patrimônio, mas só {gatilho} "
              f"{'passa' if gatilho == 1 else 'passam'} também de 80% da captação")
    teto_x = float(max(20, -(-quadro.vr_pla.max() * 1.1 // 2) * 2))
    teto_y = max(1.0, float(quadro.vr_cr.max()) * 1.05)

    dados = XyChartData()
    series = []
    for grupo, cor, tamanho in (("Enquadrado", NEUTRO, 7), ("Monitorar", ATENCAO, 9), ("Desenquadrado", ALERTA, 10)):
        parte = quadro[quadro.grupo == grupo]
        if parte.empty:
            continue
        serie = dados.add_series(grupo)
        for _, r in parte.iterrows():
            serie.add_data_point(float(r.vr_pla), float(r.vr_cr))
        series.append((grupo, cor, tamanho, parte))
    limite_pla = dados.add_series("6× PLA")
    limite_pla.add_data_point(6, 0)
    limite_pla.add_data_point(6, teto_y)
    limite_cr = dados.add_series("80% do CR")
    limite_cr.add_data_point(0, .8)
    limite_cr.add_data_point(teto_x, .8)

    forma = slide.shapes.add_chart(XL_CHART_TYPE.XY_SCATTER, MARGEM, Inches(1.95), Inches(8.6), Inches(4.75), dados)
    grafico = forma.chart
    _fonte_grafico(grafico)
    grafico.has_legend = True
    grafico.legend.position = XL_LEGEND_POSITION.TOP
    grafico.legend.include_in_layout = False
    grafico.legend.font.size = Pt(10)
    plot = grafico.plots[0]
    for i, (grupo, cor, tamanho, parte) in enumerate(series):
        s = plot.series[i]
        s.format.line.fill.background()
        s.marker.style = XL_MARKER_STYLE.CIRCLE
        s.marker.size = tamanho
        s.marker.format.fill.solid()
        s.marker.format.fill.fore_color.rgb = cor
        s.marker.format.line.color.rgb = BRANCO
        rotular = parte.nome.tolist() if grupo != "Enquadrado" else parte[(parte.vr_pla > 8) | (parte.vr_cr > .7)].nome.tolist()
        for k, (_, r) in enumerate(parte.iterrows()):
            if r.nome not in rotular:
                continue
            rotulo = s.points[k].data_label
            rotulo.has_text_frame = True
            rotulo.text_frame.text = r.nome
            rotulo.position = XL_LABEL_POSITION.RIGHT
            fonte = rotulo.text_frame.paragraphs[0].runs[0].font
            fonte.size = Pt(9)
            fonte.name = FONTE
            fonte.color.rgb = TINTA if grupo != "Enquadrado" else SUAVE
    for s in list(plot.series)[len(series):]:
        s.marker.style = XL_MARKER_STYLE.NONE
        s.format.line.color.rgb = NEUTRO
        s.format.line.width = Pt(1)
        s.format.line.dash_style = MSO_LINE_DASH_STYLE.DASH
        s.smooth = False
    eixo_x, eixo_y = grafico.category_axis, grafico.value_axis
    eixo_x.minimum_scale, eixo_x.maximum_scale = 0, teto_x
    eixo_x.major_unit = 2
    eixo_y.minimum_scale, eixo_y.maximum_scale = 0, teto_y
    eixo_y.tick_labels.number_format = "0%"
    eixo_y.tick_labels.number_format_is_linked = False
    eixo_x.tick_labels.number_format = '0"×"'
    eixo_x.tick_labels.number_format_is_linked = False
    _eixo_discreto(eixo_x)
    _eixo_discreto(eixo_y, grade=True)
    _titulo_eixo(eixo_x, "VR em vezes o PLA")
    _titulo_eixo(eixo_y, "VR em % do CR")
    _so_marcadores(grafico, [len(series), len(series) + 1])

    # Leitura à direita.
    x = Inches(9.55)
    _texto(slide, x, Inches(2.15), Inches(3.2), Inches(0.3), "Como ler", tamanho=13, cor=TINTA, negrito=True)
    leitura = [
        "Cada ponto é uma instituição.",
        "À direita da linha de 6×, o VR já supera seis vezes o patrimônio.",
        "Acima da linha de 80%, o VR é a maior parte da captação.",
        "Só quem passa das duas linhas aciona o gatilho I e pode ter de alocar em títulos públicos.",
    ]
    _texto(slide, x, Inches(2.6), Inches(3.2), Inches(3.4), leitura, tamanho=12, cor=TEXTO)
    _moldura(slide, titulo, kicker, f"Posição em {F.rotulo(data_base)}. Fonte: BCB, IF.data e balancete 4010; cálculo do Toma Conta.", 2)


def _slide_evolucao(prs, quadro: pd.DataFrame, cenario: str, data_base: str, kicker: str) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    ma_col = f"ma_{cenario}"
    datas = [d for d in sorted(quadro.data_base.unique()) if F.INICIO_MA <= d <= data_base]
    ultimas = datas[-6:]
    hist = quadro[quadro.data_base.isin(datas)]
    totais = hist.groupby("data_base")[ma_col].sum().reindex(datas).fillna(0)
    com_ma = hist[hist.data_base.isin(ultimas) & (hist[ma_col] > 0)].nome.unique().tolist()
    pivo = (hist[hist.nome.isin(com_ma) & hist.data_base.isin(ultimas)]
            .pivot_table(index="nome", columns="data_base", values=ma_col, aggfunc="sum").reindex(columns=ultimas))
    pivo = pivo.loc[pivo[ultimas[-1]].fillna(0).sort_values(ascending=False).index] if not pivo.empty else pivo

    fim = totais.iloc[-1]
    anterior = totais.iloc[-2] if len(totais) > 1 else fim
    direcao = "caiu" if fim < anterior else "subiu"
    titulo = (f"O montante a alocar {direcao} de R$ {_bi(anterior)} bi para R$ {_bi(fim)} bi "
              f"em {F.rotulo(datas[-1])}")
    if datas[-1] == F.INICIO_4010:
        titulo += ", com a troca do VR estimado pelo VR reportado no balancete 4010"
    elif len(totais) > 1:
        titulo += f", ante R$ {_bi(totais.max())} bi no pico, em {F.rotulo(totais.idxmax())}"
    saem, entram = [], []
    if len(ultimas) > 1 and not pivo.empty:
        antes, agora = pivo[ultimas[-2]].fillna(0), pivo[ultimas[-1]].fillna(0)
        saem = [n for n in pivo.index if antes[n] > 0 and agora[n] == 0]
        entram = [n for n in pivo.index if antes[n] == 0 and agora[n] > 0]

    # Linha do total à esquerda.
    dados = CategoryChartData()
    dados.categories = [F.rotulo(d) for d in datas]
    dados.add_series("MA TPF total", [round(v / 1e9, 2) for v in totais])
    forma = slide.shapes.add_chart(XL_CHART_TYPE.LINE_MARKERS, MARGEM, Inches(2.0), Inches(5.6), Inches(4.6), dados)
    grafico = forma.chart
    _fonte_grafico(grafico)
    grafico.has_legend = False
    serie = grafico.plots[0].series[0]
    serie.format.line.color.rgb = AZUL
    serie.format.line.width = Pt(2.25)
    serie.smooth = False
    serie.marker.style = XL_MARKER_STYLE.CIRCLE
    serie.marker.size = 6
    serie.marker.format.fill.solid()
    serie.marker.format.fill.fore_color.rgb = AZUL
    serie.marker.format.line.color.rgb = BRANCO
    ultimo = serie.points[len(datas) - 1].data_label
    ultimo.has_text_frame = True
    ultimo.text_frame.text = f"R$ {_bi(fim)} bi"
    ultimo.position = XL_LABEL_POSITION.ABOVE
    ultimo.text_frame.paragraphs[0].runs[0].font.bold = True
    ultimo.text_frame.paragraphs[0].runs[0].font.color.rgb = TINTA
    _eixo_discreto(grafico.category_axis)
    grafico.category_axis.tick_labels.font.size = Pt(9)
    _eixo_discreto(grafico.value_axis, grade=True)
    grafico.value_axis.tick_labels.number_format = '#,##0'
    grafico.value_axis.tick_labels.number_format_is_linked = False
    grafico.value_axis.minimum_scale = 0
    _texto(slide, MARGEM, Inches(1.75), Inches(5.6), Inches(0.3), "MA TPF total, R$ bi", tamanho=12, cor=TINTA, negrito=True)

    # Tabela por instituição à direita, períodos nas colunas.
    x = Inches(6.65)
    _texto(slide, x, Inches(1.75), Inches(6.1), Inches(0.3), "Por instituição, R$ bi", tamanho=12, cor=TINTA, negrito=True)
    linhas = max(len(pivo), 1) + 2
    forma = slide.shapes.add_table(linhas, len(ultimas) + 1, x, Inches(2.1), Inches(6.08), Inches(0.34) * linhas)
    tabela = forma.table
    tabela.columns[0].width = Inches(1.7)
    for j in range(1, len(ultimas) + 1):
        tabela.columns[j].width = Emu(int((Inches(6.08) - Inches(1.7)) / len(ultimas)))
    _celula(tabela.cell(0, 0), "", tamanho=10)
    for j, d in enumerate(ultimas, start=1):
        _celula(tabela.cell(0, j), F.rotulo(d), cor=SUAVE, tamanho=10)
    if pivo.empty:
        _celula(tabela.cell(1, 0), "Nenhuma instituição com MA", alinhar=PP_ALIGN.LEFT, tamanho=11)
        for j in range(1, len(ultimas) + 1):
            _celula(tabela.cell(1, j), "—", tamanho=11)
    for i, (nome, valores) in enumerate(pivo.iterrows(), start=1):
        _celula(tabela.cell(i, 0), nome, alinhar=PP_ALIGN.LEFT, cor=TINTA, tamanho=11)
        for j, d in enumerate(ultimas, start=1):
            v = valores[d]
            _celula(tabela.cell(i, j), _bi(v) if pd.notna(v) and v > 0 else "—", tamanho=11)
    i_total = linhas - 1
    _celula(tabela.cell(i_total, 0), "Total", alinhar=PP_ALIGN.LEFT, negrito=True, cor=TINTA, tamanho=11, fundo=FUNDO)
    for j, d in enumerate(ultimas, start=1):
        _celula(tabela.cell(i_total, j), _bi(totais[d]), negrito=True, cor=TINTA, tamanho=11, fundo=FUNDO)
    _tabela_limpa(tabela)
    movimentos = []
    if saem:
        movimentos.append(f"Saem da lista em {F.rotulo(ultimas[-1])}: {_lista(saem)}.")
    if entram:
        movimentos.append(f"Entram: {_lista(entram)}.")
    if movimentos:
        _texto(slide, x, Inches(2.1) + Inches(0.34) * linhas + Inches(0.15), Inches(6.08), Inches(0.5),
               " ".join(movimentos), tamanho=11, cor=TEXTO)
    nota = ("MA TPF a partir de jun/24, quando a regra passou a valer. Até jun/26 o VR é estimado pelo IF.data "
            "(a4 + c1 + c2); depois, reportado no 4010 quando disponível. Fonte: BCB; cálculo do Toma Conta.")
    _moldura(slide, titulo, kicker, nota, 3)


def gerar_apresentacao(quadro: pd.DataFrame, cenario: str, data_base: str) -> bytes:
    prs = Presentation()
    prs.slide_width, prs.slide_height = LARGURA, ALTURA
    posicao = quadro[quadro.data_base == data_base]
    kicker = f"FGC · Res. CMN 5.114{' e 5.295' if cenario == '5295' else ''} | {F.rotulo(data_base)}"
    _slide_conclusao(prs, posicao, cenario, data_base, kicker)
    _slide_dispersao(prs, posicao, cenario, data_base, kicker)
    # O montante a alocar só existe a partir de jun/24; antes disso, o slide 1 já mostra quem aciona o gatilho I.
    if data_base >= F.INICIO_MA:
        _slide_evolucao(prs, quadro, cenario, data_base, kicker)
    buffer = BytesIO()
    prs.save(buffer)
    return buffer.getvalue()

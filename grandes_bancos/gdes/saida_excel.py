"""Gera data/bundled/grandes_bancos/mascara.xlsx: mesma cara da planilha manual, pronta para colar em Sheet ou PowerPoint."""
from __future__ import annotations

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from . import carteira, extrair, mascara, quadros

COR = {b: quadros.cor(b, "fundo").lstrip("#") for b in quadros.CORES}   # fundo do cabeçalho de cada banco
FMT = {"bi0": "#,##0", "bi1": "#,##0.0;[Red]-#,##0.0", "pct1": "0.0%;[Red]-0.0%", "pct0": "0%", "x1": "0.0", "int": "#,##0"}
BRANCO, CINZA = Font(color="FFFFFF", bold=True), PatternFill("solid", fgColor="3F4350")
FINA = Side(style="thin", color="D5D8DE")
CENTRO = Alignment(horizontal="center")      # colunas de dados centralizadas; a primeira (rótulos) fica à esquerda


def _cab(ws, lin, col, texto, fill, largura=None, font=BRANCO):
    c = ws.cell(lin, col, texto)
    c.fill, c.font, c.alignment = fill, font, Alignment(horizontal="center", vertical="center")
    if largura:
        ws.column_dimensions[get_column_letter(col)].width = largura
    return c


def _aba_mascara(wb, titulo, dados, colunas, nota):
    ws = wb.create_sheet(titulo)
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 38
    ws.cell(1, 1, nota).font = Font(italic=True, color="666666")
    _cab(ws, 3, 1, "R$ bi", CINZA)
    col = 2
    for b in extrair.bancos():
        ws.merge_cells(start_row=2, start_column=col, end_row=2, end_column=col + len(colunas) - 1)
        _cab(ws, 2, col, quadros.NOMES[b], PatternFill("solid", fgColor=COR[b]))
        for i, c in enumerate(colunas):
            _cab(ws, 3, col + i, c, CINZA, 9.5)
        col += len(colunas) + 1
        ws.column_dimensions[get_column_letter(col - 1)].width = 1.5
    lin = 4
    for chave, rotulo, formato, estilo in mascara.LINHAS:
        if chave is None:
            ws.row_dimensions[lin].height = 6
            lin += 1
            continue
        r = ws.cell(lin, 1, ("      " if estilo == "recuo2" else "   " if estilo == "recuo" else "") + rotulo)
        r.font = Font(bold=estilo == "forte", italic=estilo == "recuo2")
        col = 2
        for b in extrair.bancos():
            for i, c in enumerate(colunas):
                v = dados[b][c].get(chave)
                cel = ws.cell(lin, col + i, v)
                cel.number_format = FMT[formato]
                cel.alignment = CENTRO
                cel.font = Font(bold=estilo == "forte", italic=estilo == "recuo2")
            col += len(colunas) + 1
        lin += 1
    ws.freeze_panes = "B4"


def _aba_qualidade(wb, tris, ser):
    ws = wb.create_sheet("Qualidade")
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 42
    lin = 1
    for chave, rotulo, formato in quadros.QUALIDADE:
        if not ser.get(chave):
            continue
        _cab(ws, lin, 1, rotulo, CINZA).alignment = Alignment(horizontal="left")
        for j, t in enumerate(tris):
            _cab(ws, lin, 2 + j, t, CINZA, 9.5)
        lin += 1
        for b in extrair.bancos():
            if b not in ser[chave]:
                continue
            ws.cell(lin, 1, quadros.NOMES[b])
            for j, v in enumerate(ser[chave][b]):
                c = ws.cell(lin, 2 + j, v)
                c.number_format, c.alignment = FMT[formato], CENTRO
            lin += 1
        lin += 1
    ws.freeze_panes = "B1"


def _rotulo_cart(ws, lin, rotulo, estilo):
    rec = "      " if estilo == "recuo2" else "   " if estilo == "recuo" else ""
    ws.cell(lin, 1, rec + rotulo).font = Font(bold=estilo == "forte", italic=estilo in ("it", "recuo2"))


def _aba_carteira(wb, res):
    ws = wb.create_sheet("Carteira")
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 34
    ws.cell(1, 1, "Máscara de carteira (R$ bi): último trimestre de cada banco, anterior, um ano antes, YoY e QoQ. "
                  "Célula vazia = o banco não abre a linha.").font = Font(italic=True, color="666666")
    col = 2
    for b, r in res.items():
        ws.merge_cells(start_row=2, start_column=col, end_row=2, end_column=col + 4)
        _cab(ws, 2, col, quadros.NOMES[b], PatternFill("solid", fgColor=COR[b]))
        for i, t in enumerate(r["periodos"] + ["YoY", "QoQ"]):
            _cab(ws, 3, col + i, t, CINZA, 9.5)
        col += 6
    lin = 4
    for chave, rotulo, estilo, formato in carteira.LINHAS:
        if chave is None:
            ws.row_dimensions[lin].height = 6
            lin += 1
            continue
        _rotulo_cart(ws, lin, rotulo, estilo)
        col = 2
        for b, r in res.items():
            v = r["linhas"][chave]
            for k in range(5 if formato == "bi1" else 3):
                c = ws.cell(lin, col + k, v[k])
                c.number_format = ("#,##0.0" if formato == "bi1" else "0.0%") if k < 3 else "+0.0%;[Red]-0.0%"
                c.alignment = CENTRO
                c.font = Font(bold=estilo == "forte", italic=estilo == "it")
            col += 6
        lin += 1
    ws.freeze_panes = "B4"


def _aba_carteira_banco(wb, banco, ts, cols):
    ws = wb.create_sheet(f"Cart. {quadros.CURTO[banco]}")
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 34
    _cab(ws, 1, 1, quadros.NOMES[banco], PatternFill("solid", fgColor=COR[banco]))
    _cab(ws, 2, 1, "R$ bilhões", CINZA)
    for j, t in enumerate(ts):
        _cab(ws, 2, 2 + j, t, CINZA, 9.5)
    lin = 3
    for chave, rotulo, estilo, formato in carteira.LINHAS:
        if chave is None:
            ws.row_dimensions[lin].height = 6
            lin += 1
            continue
        _rotulo_cart(ws, lin, rotulo, estilo)
        for j, t in enumerate(ts):
            c = ws.cell(lin, 2 + j, cols[t].get(chave))
            c.number_format = "#,##0.0" if formato == "bi1" else "0.0%"
            c.font, c.alignment = Font(bold=estilo == "forte", italic=estilo == "it"), CENTRO
        lin += 1
    ws.freeze_panes = "B3"


def _aba_guidance(wb, g):
    ws = wb.create_sheet("Guidance")
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 38
    ws.cell(1, 1, f"Guidance p/ {g['ano']} (fonte: apresentações de resultados; conferido contra o PDF a cada trimestre)").font = Font(italic=True, color="666666")
    col = 2
    for b in ["itau", "bradesco", "santander", "bb"]:
        blocos = [("Original", "original")]
        if any(m["revisado_em"] for m in g["bancos"][b].values()):
            blocos.append(("Atual", "atual"))
        for titulo, campo in blocos:
            ws.merge_cells(start_row=2, start_column=col, end_row=2, end_column=col + 2)
            _cab(ws, 2, col, f"{quadros.NOMES[b]} — {titulo}", PatternFill("solid", fgColor=COR[b]))
            for i, t in enumerate(["Mín", "Máx", "Média"]):
                _cab(ws, 3, col + i, t, CINZA, 9)
            for i, l in enumerate(g["linhas"]):
                m = g["bancos"][b].get(l["chave"])
                if i == 0 or True:
                    ws.cell(4 + i, 1, ("   " if l.get("recuo") else "") + l["rotulo"])
                if not m:
                    continue
                f = m[campo]
                div = 100 if l["un"] == "pct" else 1
                fmt = "0.0%" if l["un"] == "pct" else "0.0"
                destaque = campo == "atual" and m["revisado_em"]
                for k, x in enumerate([f["min"] / div, f["max"] / div, (f["min"] + f["max"]) / 2 / div]):
                    c = ws.cell(4 + i, col + k, x)
                    c.number_format, c.alignment = fmt, CENTRO
                    if destaque:
                        c.fill = PatternFill("solid", fgColor="FFF2A8")
            col += 4


def gerar(base, caminho=None):
    idx = extrair.visao(base)
    colunas = mascara.colunas_padrao(idx)
    wb = Workbook()
    wb.remove(wb.active)
    _aba_mascara(wb, "Máscara", mascara.montar(base, colunas, "revisada"), colunas,
                 "Visão revisada: todos os trimestres com os números da planilha de RI mais recente (pro forma).")
    _aba_mascara(wb, "Máscara (original)", mascara.montar(base, colunas, "original"), colunas,
                 "Visão original: cada trimestre como foi divulgado na época (equivale à planilha manual).")
    tris, ser = quadros.series(idx)
    _aba_qualidade(wb, tris, ser)
    _aba_carteira(wb, carteira.resumo(idx, extrair.bancos()))
    for b in extrair.bancos():
        if carteira.trimestres(idx, b):          # o BTG não abre carteira por segmento
            _aba_carteira_banco(wb, b, *carteira.por_banco(idx, b))
    _aba_guidance(wb, quadros.tabela_guidance())
    ws = wb.create_sheet("Base")
    ws.append(["banco", "item", "periodo", "valor", "safra", "origem"])
    for r in base:
        ws.append([r.banco, r.item, r.periodo, r.valor, r.safra, r.origem])
    ws.column_dimensions["F"].width = 110
    ws.column_dimensions["B"].width = 30
    ws.auto_filter.ref = ws.dimensions
    ws.freeze_panes = "A2"
    ws = wb.create_sheet("Revisões")
    ws.append(["banco", "item", "periodo", "safra_anterior", "valor_anterior", "safra_nova", "valor_novo", "diferença"])
    for r in extrair.revisoes(base):
        ws.append([r["banco"], r["item"], r["periodo"], r["safra_anterior"], r["valor_anterior"], r["safra_nova"], r["valor_novo"], r["valor_novo"] - r["valor_anterior"]])
    ws.auto_filter.ref = ws.dimensions
    destino = caminho or extrair.OUT / "mascara.xlsx"
    wb.save(destino)
    return destino

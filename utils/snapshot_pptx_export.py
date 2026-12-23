"""Resumo do Snapshot em PowerPoint, com tabelas e gráficos Office editáveis.

O exportador recebe os valores e as comparações já fechados pela tela. Peers e
4.966 usam seus próprios modelos de leitura; este módulo só compõe os slides.
Nenhuma tabela, mini-histórico ou indicador é convertido em imagem.
"""
from __future__ import annotations

from io import BytesIO
import json
import math
from collections.abc import Mapping

from .comparison_table_style import HEADER_BACKGROUND, VARIATION_COLORS
from .peers_table_model import (
    get_metric, methodology_rows, period_comparison_label, period_label,
    period_sort, short_bank, variation_tone, VARIATION_NOTE as PEERS_VARIATION_NOTE,
)


from .presentation_tables import (
    _WIDTH, _HEIGHT, _MARGIN, _CONTENT, _INK, _MUTED, _GRID, _SECTION,
    _font, _text, _slide, _borders, _cell, _table,
)


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, default=str, indent=2)


def _cell_delta(cell, display, tone, *, size=10):
    paragraph = cell.text_frame.add_paragraph()
    paragraph.text = str(display or "")
    _font(paragraph, size, color=VARIATION_COLORS.get(tone, VARIATION_COLORS["neutral"]), centered=True)


def _comparison(card, key):
    value = card.get(key)
    if isinstance(value, Mapping):
        return str(value.get("display") or "—"), str(value.get("tone") or "neutral")
    return str(value or "—"), str(card.get(f"{key}_tone") or "neutral")


def _history(slide, history, x, y, width, height, *, tone="neutral"):
    """Minigráfico nativo com planilha incorporada e lacunas preservadas."""
    from pptx.chart.data import CategoryChartData
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_CHART_TYPE, XL_MARKER_STYLE
    from pptx.oxml.xmlchemy import OxmlElement
    from pptx.util import Inches, Pt

    if not isinstance(history, Mapping):
        return False
    values, categories = list(history.get("values") or ()), list(history.get("periods") or ())
    if len(values) != len(categories):
        raise ValueError("O histórico do Snapshot exige um rótulo por valor.")
    numbers = []
    for value in values:
        try:
            number = float(value) if value is not None else None
        except (TypeError, ValueError):
            number = None
        numbers.append(number if number is not None and math.isfinite(number) else None)
    if not any(value is not None for value in numbers):
        return False
    data = CategoryChartData()
    data.categories = [str(category) for category in categories]
    data.add_series("Evolução", numbers)
    bars = history.get("kind") == "bars"
    chart = slide.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED if bars else XL_CHART_TYPE.LINE,
        Inches(x), Inches(y), Inches(width), Inches(height), data,
    ).chart
    # IDs são locais ao gráfico. O Office Mac rejeita alguns IDs acima de
    # Int32 mesmo quando cabem em UInt32; usa IDs positivos pequenos e mantém
    # todas as referências do gráfico e dos eixos no mesmo mapeamento.
    axis_ids = {
        node.get("val"): str(index + 1)
        for index, node in enumerate(chart._chartSpace.xpath(".//c:catAx/c:axId | .//c:valAx/c:axId"))
    }
    for axis_id in chart._chartSpace.xpath(".//c:axId | .//c:crossAx"):
        axis_id.set("val", axis_ids[axis_id.get("val")])
    chart.has_legend = chart.has_title = False
    chart.plots[0].has_data_labels = False
    for axis in (chart.category_axis, chart.value_axis):
        delete = axis._element.find("{http://schemas.openxmlformats.org/drawingml/2006/chart}delete")
        if delete is None:
            delete = OxmlElement("c:delete")
            axis._element.insert_element_before(delete, "c:axPos")
        delete.set("val", "1")
    for grid in chart._chartSpace.xpath(".//c:majorGridlines | .//c:minorGridlines"):
        grid.getparent().remove(grid)
    series = chart.series[0]
    if bars:
        chart.plots[0].gap_width = 45
        # Sem isto o Office pinta as barras negativas de branco.
        series.invert_if_negative = False
        # A escala justa, ancorada no zero, aproveita a altura da linha da tabela.
        known = [number for number in numbers if number is not None]
        low, high = min(0, *known), max(0, *known)
        if high > low:
            chart.value_axis.minimum_scale, chart.value_axis.maximum_scale = low, high
        series.format.fill.solid()
        series.format.fill.fore_color.rgb = RGBColor.from_string("8798A8")
        series.format.line.fill.background()
    else:
        series.marker.style = XL_MARKER_STYLE.NONE
        series.format.line.color.rgb = RGBColor.from_string("61758A")
        series.format.line.width = Pt(1.7)
        chart.plots[0].smooth = False
        # O eixo oculto começaria em zero e achataria qualquer saldo grande.
        known = [number for number in numbers if number is not None]
        if max(known) > min(known):
            margin = (max(known) - min(known)) * .1
            chart.value_axis.minimum_scale, chart.value_axis.maximum_scale = min(known) - margin, max(known) + margin
    # Um detalhe no último ponto conserva a leitura rápida sem pintar todo o
    # histórico. A cor vem da política de crédito da tela; a direção sozinha
    # não distingue melhora de risco de crescimento de um saldo contextual.
    # Exige dois pontos finais reais, evitando inferir movimento através de
    # uma lacuna ou colorir o último ponto antigo quando o atual é N/D.
    endpoint_tone = history.get("tone", tone)
    if (endpoint_tone in {"favorable", "attention"} and len(numbers) >= 2
            and numbers[-1] is not None and numbers[-2] is not None
            and numbers[-1] != numbers[-2]):
        endpoint = series.points[len(numbers) - 1]
        color = RGBColor.from_string(VARIATION_COLORS[endpoint_tone].lstrip("#"))
        if bars:
            endpoint.format.fill.solid()
            endpoint.format.fill.fore_color.rgb = color
            endpoint.format.line.fill.background()
            invert = OxmlElement("c:invertIfNegative")
            invert.set("val", "0")
            endpoint._element.xpath(f"c:dPt[c:idx/@val='{len(numbers) - 1}']")[0].find("{http://schemas.openxmlformats.org/drawingml/2006/chart}idx").addnext(invert)
        else:
            endpoint.marker.style = XL_MARKER_STYLE.CIRCLE
            endpoint.marker.size = 4
            endpoint.marker.format.fill.solid()
            endpoint.marker.format.fill.fore_color.rgb = color
            endpoint.marker.format.line.fill.background()
    # A planilha mantém o valor de cada ponto. A regra visual segue o Snapshot:
    # períodos sem valor ficam como lacuna, sem interpolação ou zero artificial.
    blanks = chart._chartSpace.chart.find("{http://schemas.openxmlformats.org/drawingml/2006/chart}dispBlanksAs")
    if blanks is None:
        blanks = OxmlElement("c:dispBlanksAs")
        chart._chartSpace.chart.insert_element_before(blanks, "c:showDLblsOverMax", "c:extLst")
    blanks.set("val", "gap")
    for parent, successors in (
        (chart._chartSpace, ("c:txPr", "c:externalData", "c:printSettings", "c:userShapes", "c:extLst")),
        (chart._chartSpace.chart.plotArea, ("c:extLst",)),
    ):
        shape_pr = OxmlElement("c:spPr")
        shape_pr.append(OxmlElement("a:noFill"))
        line = OxmlElement("a:ln")
        line.append(OxmlElement("a:noFill"))
        shape_pr.append(line)
        # spPr precede txPr/externalData na sequência OOXML.
        parent.insert_element_before(shape_pr, *successors)
    return True


# Capital e resultado abrem a lista de atenção; os demais seguem a ordem dos cards.
ATTENTION_FIRST = ("CET1", "Índice de Basileia", "Patrimônio Líquido", "ROE Ac. Anualizado", "Inadimplência >90 dias")
PANEL_TITLES = ("Porte, capital e rentabilidade", "Funding e qualidade da carteira")
PANEL_GAP = .25
PANEL_TOP = 1.38
PANEL_HEADER = .46
PANEL_BODY = 4.44
PANEL_WIDTHS = (2.1, 1.25, 1.0, 1.0)


def attention_line(cards, yoy_label, limit=3):
    """Pontos de atenção por regra: só o que a variação em 12 meses já marca em vermelho."""
    flagged = [card for card in cards if _comparison(card, "yoy")[1] == "attention"]
    flagged.sort(key=lambda card: ATTENTION_FIRST.index(card["label"]) if card["label"] in ATTENTION_FIRST else len(ATTENTION_FIRST))
    parts = [f"{card['label']} {card.get('value')} ({_comparison(card, 'yoy')[0].lstrip('↑↓ ')} vs {yoy_label})" for card in flagged[:limit]]
    return "Pontos de atenção: " + "; ".join(parts) + "." if parts else ""


def _snapshot_panel(slide, group, title, x, width, labels, titles=("QoQ", "YoY")):
    from pptx.util import Inches
    current, qoq_label, yoy_label = labels
    widths = [*PANEL_WIDTHS, width - sum(PANEL_WIDTHS)]
    row_height = PANEL_BODY / len(group)
    table = slide.shapes.add_table(len(group) + 1, 5, Inches(x), Inches(PANEL_TOP), Inches(width), Inches(PANEL_HEADER + PANEL_BODY)).table
    for column, column_width in zip(table.columns, widths):
        column.width = Inches(column_width)
    for index, row in enumerate(table.rows):
        row.height = Inches(PANEL_HEADER if index == 0 else row_height)
    for column, header in enumerate((title, current, f"{titles[0]}\n{qoq_label}", f"{titles[1]}\n{yoy_label}", "Evolução")):
        _cell(table.cell(0, column), header, size=10, header=True, centered=column > 0)
    for row, card in enumerate(group, 1):
        label_cell = table.cell(row, 0)
        _cell(label_cell, card.get("label") or "Indicador", size=11)
        subtitle = str(card.get("subtitle") or "")
        if subtitle:
            paragraph = label_cell.text_frame.add_paragraph()
            paragraph.text = subtitle
            _font(paragraph, 8.5, color=_MUTED)
        formatted = str(card.get("value") or "N/D")
        marker = str(card.get("status_marker") or "")
        _cell(table.cell(row, 1), formatted + (marker if marker and not formatted.endswith(marker) else ""), size=12, bold=True, centered=True)
        for column, comparison in ((2, "qoq"), (3, "yoy")):
            display, tone = _comparison(card, comparison)
            _cell(table.cell(row, column), display, size=10, centered=True, color=VARIATION_COLORS.get(tone, VARIATION_COLORS["neutral"]))
        for column in (1, 2, 3):
            table.cell(row, column).margin_left = table.cell(row, column).margin_right = Inches(.03)
        _cell(table.cell(row, 4), "", centered=True)
        _, qoq_tone = _comparison(card, "qoq")
        chart_y = PANEL_TOP + PANEL_HEADER + (row - 1) * row_height + .05
        if not _history(slide, card.get("history"), x + sum(PANEL_WIDTHS) + .03, chart_y, widths[4] - .06, row_height - .1, tone=qoq_tone):
            _cell(table.cell(row, 4), "N/D", size=10, centered=True, color=_MUTED)


def _snapshot_slides(prs, snapshot):
    cards = list(snapshot.get("cards") or ())
    if not cards:
        raise ValueError("O resumo exige os indicadores do Snapshot.")
    grouped = [
        [card for card in cards if card.get("group") != "support"],
        [card for card in cards if card.get("group") == "support"],
    ]
    if not grouped[1]:
        grouped = [cards[:8], cards[8:]]
    if not grouped[1] or any(len(group) > 8 for group in grouped):
        raise ValueError("Os dois painéis do Snapshot comportam até oito indicadores cada.")
    bank, base = str(snapshot.get("bank") or "Instituição"), str(snapshot.get("base") or "")
    current = str(snapshot.get("period_label") or snapshot.get("period") or "N/D")
    qoq_label = str(snapshot.get("qoq_label") or snapshot.get("qoq_period_label") or "Trimestre anterior")
    yoy_label = str(snapshot.get("yoy_label") or snapshot.get("yoy_period_label") or "Mesmo trimestre anterior")
    slide = _slide(prs, "Snapshot · " + short_bank(bank), f"{current}  ·  {base}", len(prs.slides) + 1)
    attention = attention_line(cards, yoy_label)
    if attention:
        _text(slide, _MARGIN, 1.08, _CONTENT, .24, attention, 11, bold=True, color=VARIATION_COLORS["attention"])
    width = (_CONTENT - PANEL_GAP) / 2
    for index, group in enumerate(grouped):
        _snapshot_panel(slide, group, PANEL_TITLES[index], _MARGIN + index * (width + PANEL_GAP), width, (current, qoq_label, yoy_label),
                        (snapshot.get("qoq_title") or "QoQ", snapshot.get("yoy_title") or "YoY"))
    source_footer = "BCB IFData individual: trimestral; relatório e escopo de cada linha nas notas do slide." if base == "Individual" else "BCB IFData: trimestral; Cadoc 4060: mensal, alinhado ao fechamento trimestral."
    footer = [source_footer + " Verde: favorável; vermelho: atenção; cinza: contextual. N/D: dado ou comparação indisponível."]
    notes = snapshot.get("source_notes") or snapshot.get("notes") or ()
    if isinstance(notes, str):
        notes = [notes]
    footer += [str(note) for note in notes if note][:3]
    _text(slide, _MARGIN, 6.38, _CONTENT, .8, "\n".join(footer), 9, color=_MUTED)
    slide.notes_slide.notes_text_frame.text = _json({
        "section": "Snapshot", "snapshot": {key: value for key, value in snapshot.items() if key != "cards"},
        "cards": cards,
        "methodology": "Níveis, deltas, unidades e cores são os mesmos enviados pela tela. Históricos são gráficos Office editáveis com os mesmos pontos e lacunas.",
    })


def _unavailable_slide(prs, snapshot, title, reason):
    slide = _slide(prs, title, f"{snapshot.get('bank', 'Instituição')}  ·  {snapshot.get('base', '')}", len(prs.slides) + 1)
    _text(slide, _MARGIN, 1.64, _CONTENT, .55, "N/D para o recorte do Snapshot", 23, bold=True)
    _text(slide, _MARGIN, 2.47, 10.9, 1.5, reason or "Os dados necessários não estão disponíveis no período e perímetro selecionados.", 17, color=_MUTED)
    _text(slide, _MARGIN, 6.65, _CONTENT, .5, "A ausência permanece explícita. Os valores de outro perímetro não substituem este recorte.", 10, color=_MUTED)
    slide.notes_slide.notes_text_frame.text = _json({"section": title, "status": "unavailable", "reason": reason, "bank": snapshot.get("bank"), "base": snapshot.get("base")})


# No material de comitê, estes indicadores têm lugar no Balanço, na DRE ou na Carteira 4.966.
COMMITTEE_REPEATED_METRICS = {
    "Ativo Total", "Depósitos Totais", "Patrimônio Líquido (PL)", "Inadimplência", "Inadimplência / Carteira Total",
    "PDD / Inadimplência (arrasto)", "Índice de Capital Principal (CET1)", "Índice de Basileia Total (%)",
    "Lucro Líquido Acumulado", "ROE Acumulado YTD (%)",
}


def _history_title(query):
    """Com uma só instituição, a tabela é um histórico; só com pares ela compara."""
    return "Tabela de Peers" if query and len(query.get("banks") or ()) > 1 else "Histórico trimestral"


def _peers_slides(prs, snapshot, query, reason, *, committee=False):
    title = _history_title(query)
    if not query or not query.get("periods") or not query.get("metrics") or not query.get("banks"):
        _unavailable_slide(prs, snapshot, title, reason)
        return
    if committee:
        query = {**query, "metrics": [key for key in query["metrics"] if key not in COMMITTEE_REPEATED_METRICS]}
    periods = sorted(set(query["periods"]), key=period_sort)[-3:]
    lookup = {(cell["metric"], cell["bank"], cell["period"]): cell for cell in query["cells"]}
    # O contexto do Snapshot normalmente tem uma instituição. A paginação
    # também conserva legibilidade quando o chamador fornece até três pares.
    for bank_start in range(0, len(query["banks"]), 3):
        banks = query["banks"][bank_start:bank_start + 3]
        for start in range(0, len(query["metrics"]), 8):
            keys = query["metrics"][start:start + 8]
            slide = _slide(prs, title, f"{query['base']}  ·  {query['scale']}  ·  {', '.join(short_bank(bank) for bank in banks)}", len(prs.slides) + 1)
            rows = []
            section = None
            for key in keys:
                metric = get_metric(key, query["base"])
                if section != metric.section:
                    rows.append(("section", metric.section))
                    section = metric.section
                rows.append(("metric", key))
            column_count = 1 + len(banks) * len(periods)
            widths = [4.1] + [(_CONTENT - 4.1) / (column_count - 1)] * (column_count - 1)
            metric_height = min(.48, (4.95 - .64 - .23 * sum(kind == "section" for kind, _ in rows)) / len(keys))
            heights = [.64] + [.23 if kind == "section" else metric_height for kind, _ in rows]
            table = _table(slide, len(rows) + 1, column_count, 1.3, heights, widths)
            _cell(table.cell(0, 0), "Indicador", header=True, size=13)
            for bank_index, bank in enumerate(banks):
                for period_index, period in enumerate(periods):
                    header = (short_bank(bank) + " · " if len(banks) > 1 else "") + period_label(period)
                    _cell(table.cell(0, 1 + bank_index * len(periods) + period_index), header + "\n" + period_comparison_label(period, query["mode"]), size=11, header=True, centered=True)
            for row_index, (kind, value) in enumerate(rows, 1):
                if kind == "section":
                    table.cell(row_index, 0).merge(table.cell(row_index, column_count - 1))
                    _cell(table.cell(row_index, 0), value, size=11, bold=True, background=_SECTION)
                    continue
                metric = get_metric(value, query["base"])
                unit = query["scale"].replace("R$ bilhões", "R$ bi").replace("R$ milhões", "R$ mm") if metric.unit == "R$" else metric.unit
                row_label = metric.label if metric.label.endswith(f"({unit})") else f"{metric.label} ({unit})"
                _cell(table.cell(row_index, 0), row_label, size=13)
                for bank_index, bank in enumerate(banks):
                    for period_index, period in enumerate(periods):
                        cell = lookup.get((value, bank, period), {})
                        target = table.cell(row_index, 1 + bank_index * len(periods) + period_index)
                        display = cell.get("display") or "N/D"
                        if cell.get("variation") == "Quebra em 2025" and cell.get("value") is not None:
                            display += "*"
                        if cell.get("status") in {"warning", "critical"} and not display.endswith("†"):
                            display += "†"
                        _cell(target, display, size=14, bold=True, centered=True)
                        _cell_delta(target, cell.get("variation") or "", variation_tone(metric, cell.get("direction"), cell.get("status", "unavailable"), reference_status=cell.get("reference_status")), size=10)
            source_footer = "BCB IFData Rel. 1 individual (trimestral)." if query["base"] == "Individual" else "BCB IFData (trimestral) / Cadoc 4060 (mensal)."
            footer = source_footer + " " + PEERS_VARIATION_NOTE
            footer += "\nVerde: favorável; vermelho: atenção; cinza: contextual. †: alerta de qualidade; *: quebra de série. Detalhes de cálculo e fontes nas notas do slide."
            if len(periods) < 3:
                footer += f" Apenas {len(periods)} período(s) disponível(is) neste recorte."
            _text(slide, _MARGIN, 6.60, _CONTENT, .61, footer, 9.5, color=_MUTED)
            slide.notes_slide.notes_text_frame.text = _json({
                "query": {key: value for key, value in query.items() if key != "cells"},
                "methodology": methodology_rows({**query, "metrics": keys}),
                "cells": [cell for cell in query["cells"] if cell["metric"] in keys and cell["bank"] in banks and cell["period"] in periods],
            })


def _carteira_slides(prs, snapshot, model, reason, *, committee=False):
    from pptx.util import Inches
    from tabs.carteira_4966 import (
        ROW_SPECS, MetricCell, VARIATION_NOTE, COLOR_NOTE, cell_delta,
        format_brl_millions, format_percentage, quality_issue_message,
    )
    if model is None or not model.periods:
        _unavailable_slide(prs, snapshot, "Carteira 4.966", reason)
        return
    periods = sorted(set(model.periods), key=period_sort)[-3:]
    groups = [
        ("Classificação da carteira", [spec for spec in ROW_SPECS if spec.group == "classification"]),
        ("Atrasos, provisão e cobertura", [spec for spec in ROW_SPECS if spec.group != "classification"]),
    ]
    if committee:
        groups = [("Classificação, atrasos, provisão e cobertura", list(ROW_SPECS))]
    base_label = model.period_labels.get(model.base_period, period_label(model.base_period)) if model.base_period else "N/D"
    value_size, delta_size, label_size = (10, 7.5, 10) if committee else (14, 10, 13)
    for title, specs in groups:
        slide = _slide(prs, "Carteira 4.966", f"{short_bank(snapshot.get('bank') or 'Instituição')}  ·  {snapshot.get('base') or 'Consolidada / Prudencial'}  ·  {title}", len(prs.slides) + 1)
        columns = 1 + len(periods) * 2
        widths = [4.15] + [(_CONTENT - 4.15) / (columns - 1)] * (columns - 1)
        row_height = .335 if committee else .49 if len(specs) > 5 else .64
        heights = [.46 if committee else .53, .26 if committee else .30] + [row_height] * len(specs)
        table = _table(slide, len(specs) + 2, columns, 1.22 if committee else 1.47, heights, widths)
        table.cell(0, 0).merge(table.cell(1, 0))
        _cell(table.cell(0, 0), "Indicador", header=True, size=13)
        for index, period in enumerate(periods):
            first = 1 + index * 2
            table.cell(0, first).merge(table.cell(0, first + 1))
            previous = cell_delta(model, specs[0], period).reference_period
            reference = model.period_labels.get(previous, period_label(previous)) if previous else "N/D"
            _cell(table.cell(0, first), model.period_labels.get(period, period_label(period)) + "\nQoQ vs " + reference, header=True, centered=True, size=11)
            for offset, unit in enumerate(("R$ mm", f"% base {base_label}")):
                _cell(table.cell(1, first + offset), unit, header=True, centered=True, size=10)
        for row_index, spec in enumerate(specs, 2):
            _cell(table.cell(row_index, 0), "Carteira 4.966 total" if spec.key == "total_portfolio" else spec.label, size=label_size, bold=spec.emphasis)
            for period_index, period in enumerate(periods):
                value = model.cells.get(spec.key, {}).get(period, MetricCell(None))
                first = 1 + period_index * 2
                if spec.layout == "paired":
                    targets = [(table.cell(row_index, first), value.primary, False), (table.cell(row_index, first + 1), value.secondary, True)]
                else:
                    table.cell(row_index, first).merge(table.cell(row_index, first + 1))
                    targets = [(table.cell(row_index, first), value.primary, spec.layout == "percent_span")]
                marker = "*" if model.cell_quality_issues(spec.key, period) else ""
                for target, number, percent in targets:
                    display = format_percentage(number, spec.percent_decimals) if percent else format_brl_millions(number)
                    _cell(target, display + marker, size=value_size, bold=spec.emphasis, centered=True)
                    delta = cell_delta(model, spec, period, secondary=percent and spec.layout == "paired")
                    _cell_delta(target, delta.display, delta.tone, size=delta_size)
        if committee:
            # Treze linhas em uma página: o texto ocupa a altura toda, sem folga interna.
            for row in list(table.rows)[2:]:
                for cell in row.cells:
                    cell.margin_top = cell.margin_bottom = Inches(.01)
        base = model.period_labels.get(model.base_period, period_label(model.base_period)) if model.base_period else "N/D"
        footer = f"BCB IFData Rel. 16 e Rel. 2 · trimestral · {snapshot.get('base') or 'Consolidada / Prudencial'} · 4.966 desde 2025. Classificação: % da carteira-base de {base}."
        footer += "\nVencidos: operação integral com parcela >90 dias (arrasto), % da carteira do trimestre. PDD: |e2+f2+g2+h2|. Coberturas usam a PDD total."
        footer += "\n" + VARIATION_NOTE + " *: alerta de qualidade; consulte as notas do slide."
        source_notes = snapshot.get("carteira_notes") or snapshot.get("source_notes") or ()
        if isinstance(source_notes, str):
            source_notes = [source_notes]
        if source_notes and not committee:
            footer += "\n" + str(source_notes[0])
        if len(periods) < 3:
            footer += f" {len(periods)} período(s) disponível(is)."
        if committee:
            footer = f"BCB IFData Rel. 16 e Rel. 2, trimestral. Classificação: % da carteira de {base}, base comum a todas as datas. PDD: |e2+f2+g2+h2|; cobre também ativos fora dos vencidos. *: alerta de qualidade; consulte as notas do slide."
            footer += "\n" + VARIATION_NOTE
        _text(slide, _MARGIN, 6.42, _CONTENT, .87, footer, 9 if committee else 9.2, color=_MUTED)
        slide.notes_slide.notes_text_frame.text = _json({
            "periods": periods, "base_period": model.base_period, "base_value": model.base_value,
            "bank": snapshot.get("bank"), "scope": snapshot.get("base"), "source_notes": source_notes,
            "methodology": [VARIATION_NOTE, COLOR_NOTE],
            "rows": [{"key": spec.key, "label": spec.label, "definition": spec.help_text, "denominator": spec.denominator_label} for spec in specs],
            "cells": [{"key": spec.key, "period": period, "value": vars(model.cells.get(spec.key, {}).get(period, MetricCell(None))),
                       "deltas": [vars(cell_delta(model, spec, period, secondary=secondary)) for secondary in ([False, True] if spec.layout == "paired" else [False])]}
                      for spec in specs for period in periods],
            "quality": [quality_issue_message(issue) for issue in (*model.quality_issues, *model.reference_quality_issues)],
        })


def export_snapshot_powerpoint(snapshot: Mapping, peers_query=None, carteira_model=None, *, peers_unavailable_reason="", carteira_unavailable_reason="", committee_slides=None) -> bytes:
    """Exporta Snapshot (1 slide), Histórico trimestral e 4.966, nessa ordem.

    ``snapshot.cards`` contém ``label``, ``value`` (texto já formatado), ``group``
    (hero/profit/support), ``qoq`` e ``yoy`` (texto ou display/tone/reason), além
    de ``history`` opcional (periods/values/kind/tone), ``scope`` e ``source``.
    A cor do ponto final usa history.tone ou qoq.tone e exige dois pontos finais
    disponíveis. Fontes, status e ressalvas do
    payload completo são preservados nas notas editáveis de cada slide.
    """
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(_WIDTH), Inches(_HEIGHT)
    prs.core_properties.title = f"Resumo do Snapshot — {snapshot.get('bank', 'Instituição')}"
    prs.core_properties.subject = f"{snapshot.get('period_label', snapshot.get('period', ''))} | {snapshot.get('base', '')}"
    prs.core_properties.author = "Toma Conta"
    prs.core_properties.keywords = "Snapshot; Histórico trimestral; Carteira 4.966; editável"
    _snapshot_slides(prs, snapshot)
    # Material de comitê: as demonstrações entram logo depois da visão executiva.
    if committee_slides is not None:
        committee_slides(prs)
    committee = committee_slides is not None
    _peers_slides(prs, snapshot, peers_query, peers_unavailable_reason, committee=committee)
    _carteira_slides(prs, snapshot, carteira_model, carteira_unavailable_reason, committee=committee)
    if committee_slides is not None:
        from .presentation_tables import pin_run_fonts
        pin_run_fonts(prs)
    output = BytesIO()
    prs.save(output)
    return output.getvalue()


# Nome explícito para chamadores que identificam o formato pela extensão.
export_snapshot_pptx = export_snapshot_powerpoint

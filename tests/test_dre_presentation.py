"""DRE em tela e no Excel com dados sintéticos de dois exercícios."""
from io import BytesIO
from unittest.mock import MagicMock, Mock

import pandas as pd
import pytest
from openpyxl import load_workbook

import app1
from tabs import dre_conglomerado, dre_individual
from utils.ifdata_cache.base import CacheResult
from utils.ifdata_cache.derived_metrics import DRE_REQUIRED_COLUMNS, build_derived_metrics


@pytest.mark.parametrize("screen", [dre_individual, dre_conglomerado])
@pytest.mark.parametrize("previous,current,expected", [(100, 125, .25), (0, 50, None), (-100, 50, None), (-100, -200, None)])
def test_yoy_requires_positive_previous(screen, previous, current, expected):
    df = pd.DataFrame({"Instituicao": ["Banco A"] * 2, "Label": ["Lucro"] * 2, "mes": [6, 6],
                       "ano": [2025, 2026], "ytd": [previous, current]})
    value = screen.compute_yoy(df)["yoy"].iloc[-1]
    if expected is None:
        assert pd.isna(value)
    else:
        assert value == pytest.approx(expected)


def _render(monkeypatch, screen, *, quarterly=False, nomes=("BANCO A",) * 6, api_extra=None):
    common = {"Período": ["1/2025", "2/2025", "3/2025", "1/2026", "2/2026", "3/2026"],
              "Instituição": list(nomes), "CodInst": [123] * 6}
    dre = pd.DataFrame(common)
    for label in DRE_REQUIRED_COLUMNS.values():
        dre[label] = [4., 10., 20., 4., 20., 10.]
    dre[DRE_REQUIRED_COLUMNS["desp_captacao"]] = [-2., -6., -3., -5., -20., -10.]
    dre[DRE_REQUIRED_COLUMNS["desp_pdd"]] = [-1., -4., -2., -2., -8., -1.]
    principal = pd.DataFrame({**common, "Captações": [100., 150., 200., 300., 400., 500.]})
    metrics, _ = build_derived_metrics(dre, principal)

    def load(name):
        return CacheResult(True, "ok", dre if name.startswith("dre") else principal)

    ui = MagicMock(session_state={})
    ui.stop.side_effect = AssertionError("render interrompido")
    ui.columns.side_effect = lambda widths: [MagicMock() for _ in widths]
    ui.selectbox.side_effect = lambda label, options, **kw: options[-1] if label == "Base lucro" and quarterly else options[0]
    ui.multiselect.side_effect = lambda label, options, **kw: options if label.startswith("Instit") else ["3/2025", "3/2026"]
    monkeypatch.setattr(screen, "st", ui)
    manager = Mock()
    manager.carregar = load
    export = Mock()
    api = dict(vars(app1), revision_cache_data=lambda **_: lambda fn: fn,
               get_cache_manager=lambda: manager, _cache_version_token=lambda name: name,
               _carregar_manifest_bundled_cache=lambda *_: {}, _carregar_manifest_release_cache=lambda *_: {},
               _carregar_cache_com_freshness=lambda _, name, bundle: (load(name), {}),
               carregar_metricas_derivadas_slice=lambda **kwargs: metrics.copy(),
               get_cosif_description_map_cached=lambda: {}, get_cosif_metadata_for_accounts=lambda *a, **kw: {},
               _timer_reset_if_selection_changed=Mock(), _timer_render_caption=Mock(), _timer_store_elapsed=Mock(),
               _popover_exportar=export, **(api_extra or {}))
    screen.render(api)
    html = next(c.args[0] for c in ui.markdown.call_args_list if "<table" in c.args[0])
    return html, export.call_args.args[1][0][1]


@pytest.mark.parametrize("quarterly", [True, False])
def test_conglomerate_header_and_ratios_match_excel(monkeypatch, quarterly):
    html, generate = _render(monkeypatch, dre_conglomerado, quarterly=quarterly)
    sheet = load_workbook(BytesIO(generate())).worksheets[0]
    header = "Tri. / índices YTD" if quarterly else "YTD"
    assert f"<th>{header}</th>" in html and sheet["B2"].value == header
    rows = {row[0]: row[1:] for row in sheet.iter_rows(values_only=True)}
    assert rows["Desp. Captação"][0] == (-10. if quarterly else -30.)
    assert rows["Desp Captação / Captação"][0] == pytest.approx(-.10)
    assert rows["Desp PDD / Resultado Intermediação Fin. Bruto"][0] == pytest.approx(-.06)


@pytest.mark.parametrize("screen", [dre_individual, dre_conglomerado])
def test_cell_tooltips_use_full_year_with_june_of_same_year(monkeypatch, screen):
    html, _ = _render(monkeypatch, screen)
    assert "Média YTD de Captações" in html
    assert "Desp. Captação anualizada / Captações" not in html
    assert "-40 ÷ 400 = -10,00%" in html
    assert "-12 ÷ 200 = -6,00%" in html
    if screen is dre_individual:
        assert "-12 ÷ 150 = -8,00%" in html
        assert "-8 ÷ 200 = -4,00%" in html


def test_conglomerate_falls_back_to_equivalent_name(monkeypatch):
    """Sem linhas do nome escolhido no ano, valem as do nome equivalente, com ou sem espaços nas pontas."""
    esperado, _ = _render(monkeypatch, dre_conglomerado)
    nomes = ["BANCO A"] * 3 + [" BANCO A - PRUDENCIAL "] * 3
    html, _ = _render(monkeypatch, dre_conglomerado, nomes=nomes)
    linha = lambda texto: texto.split("Desp. Captação")[1].split("</tr>")[0].split("</td>", 1)[1]
    assert "-30" in linha(html)
    assert [t for t in ("-30", "-25", "-5") if t in linha(html)] == [t for t in ("-30", "-25", "-5") if t in linha(esperado)]


def test_conglomerate_does_not_normalize_names_per_row(monkeypatch):
    normalizar = Mock(side_effect=app1.normalizar_nome_instituicao)
    _render(monkeypatch, dre_conglomerado, api_extra={"normalizar_nome_instituicao": normalizar})
    # A base sintética tem 1 nome em mais de 100 linhas (rubrica x período).
    assert normalizar.call_count < 40

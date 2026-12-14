"""Mede só o registro da exportação sem clique com python -m tests.test_dre_individual_export."""
from io import BytesIO
import inspect
from statistics import median
import time
from unittest.mock import Mock

from openpyxl import load_workbook
import pandas as pd

import app1
from tabs import dre_individual


def _export_block():
    # Isola o trecho do render para usar o mesmo recorte antes e depois da mudança.
    source = inspect.getsource(dre_individual.render)
    start = source.index("    DRE_GLOSSARIO_LABEL_ALIAS =")
    stop = source.index('    with st.expander("Metodologia"', start)
    entries = [{"label": f"Linha {i}"} for i in range(32)]
    periods = [f"{q * 3:02d}/{year}" for year in (2025, 2026) for q in range(1, 5)]
    frame = pd.DataFrame([{"Label": e["label"], "PeriodoExib": p, "ytd": i + 0.25, "yoy": None}
                          for i, e in enumerate(entries) for p in periods])
    glossary = Mock(return_value={})
    callbacks = []
    env = dict(vars(dre_individual), entradas_com_label=entries, mapping_entries_ordenado=entries,
               periodos_disponiveis=periods, df_filtrado=frame, formato_por_label={"Linha 0": "pct"},
               dre_cosif_map={"Linha 0": {"depara": [{"account": "1000000009", "description": "Ativo"}]}},
               cosif_desc_pdf_map={}, normalize_cosif_code_digits=app1.normalize_cosif_code_digits,
               ifdata_to_cosif_code=app1.ifdata_to_cosif_code, load_cosif_metadata_batch_cached=glossary,
               nome_visao="Banco A", _write_excel_number_or_blank=app1._write_excel_number_or_blank,
               _popover_exportar=lambda name, options: callbacks.append(options[0][1]))
    exec("def register():\n" + source[start:stop], env)
    return env["register"], glossary, callbacks


def test_workbook_and_glossary_built_only_on_click(monkeypatch):
    register, glossary, callbacks = _export_block()
    writer = Mock(wraps=pd.ExcelWriter)
    monkeypatch.setattr(pd, "ExcelWriter", writer)
    register()
    writer.assert_not_called()
    glossary.assert_not_called()
    book = load_workbook(BytesIO(callbacks.pop()()))
    writer.assert_called_once()
    glossary.assert_called_once_with(("1000000009",))
    assert book.sheetnames == ["DRE Individual", "Glossário COSIF"]
    sheet = book.worksheets[0]
    assert sheet["B1"].value == "03/2025" and sheet["I1"].value == "12/2026"
    assert sheet["B2"].value == "YTD"
    assert sheet["B3"].value == .25 and sheet["B3"].number_format == "0.00%"
    assert sheet["I34"].value == 31.25 and sheet.freeze_panes == "B3"
    assert book.worksheets[1]["F3"].value == "Ativo"


def test_official_glossary_reads_cache_without_downloading_or_saving(tmp_path, monkeypatch):
    from data_sources import cosif_metadata as metadata
    from utils import cosif_pdf_mapping as mapping
    from utils.ifdata_cache import official_store

    monkeypatch.setattr(official_store, "get_official_read_snapshot", lambda: object())
    monkeypatch.setattr(metadata, "CACHE_PATH", tmp_path / "missing.json")
    monkeypatch.setattr(mapping, "_load_rows_csv", lambda: [])
    build, fetch, save = Mock(return_value={}), Mock(return_value={}), Mock()
    monkeypatch.setattr(mapping, "build_cosif_map_cache", build)
    monkeypatch.setattr(metadata, "fetch_cosif_metadata", fetch)
    monkeypatch.setattr(metadata, "_save_cache", save)
    mapping.get_cosif_description_map_cached()
    metadata.get_cosif_metadata_for_accounts(["1000000009"])
    assert (build.call_count, fetch.call_count, save.call_count) == (0, 0, 0)


if __name__ == "__main__":
    register, _, callbacks = _export_block()
    register()
    samples = []
    for _ in range(21):
        callbacks.clear()
        start = time.perf_counter()
        register()
        samples.append((time.perf_counter() - start) * 1_000)
    print(f"32 linhas x 8 períodos, n={len(samples)}, mediana={median(samples):.6f} ms")
    book = load_workbook(BytesIO(callbacks.pop()()))
    print([(sheet.title, sheet.max_row, sheet.max_column) for sheet in book])

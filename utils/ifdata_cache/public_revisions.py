"""Planilha de retificações. Somente registros públicos de períodos já divulgados."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
import xlsxwriter

from .public_data import digest

MAX_PER_SOURCE = 10_000
FILENAME = "revisoes.xlsx"


def _pick(path, positions):
    """Ler somente os lotes com linhas de interesse. Preservar a ordem das chaves."""
    positions = pd.Index(positions)
    selected, offset = [], 0
    for batch in pq.ParquetFile(path).iter_batches(batch_size=50_000):
        mask = positions[(positions >= offset) & (positions < offset + batch.num_rows)]
        if len(mask):
            frame = batch.take((mask - offset).tolist()).to_pandas()
            frame.index = mask
            selected.append(frame)
        offset += batch.num_rows
    if not selected:
        return pd.DataFrame()
    return pd.concat(selected).loc[positions].drop(columns=["run_id", "ingested_at"], errors="ignore")


class Revisions:
    """Uma linha por versão do registro. Pares de alteração aparecem juntos."""

    def __init__(self):
        self.sheets = {}
        self.partial = []

    def add(self, name, old_path, new_path, removed, added, changed_old=(), changed_new=()):
        count = len(removed) + len(added) + len(changed_old)
        if not count:
            return
        if count > MAX_PER_SOURCE:
            self.partial.append(name)
        # Priorizar remoções, alterações e, por último, inclusões retroativas.
        removed = list(removed[:MAX_PER_SOURCE])
        limit = MAX_PER_SOURCE - len(removed)
        old = list(changed_old[:limit])
        new = list(changed_new[:limit])
        added = list(added[:limit - len(old)])
        a, b = _pick(old_path, removed + old), _pick(new_path, new + added)
        fields = list(dict.fromkeys([*a.columns, *b.columns]))
        before = a.reindex(columns=fields).itertuples(index=False, name=None)
        after = b.reindex(columns=fields).itertuples(index=False, name=None)
        rows = [("Removido", "Anterior", *next(before)) for _ in removed]
        for _ in old:
            rows.append(("Alterado", "Anterior", *next(before)))
            rows.append(("Alterado", "Prévia", *next(after)))
        rows.extend(("Incluído", "Prévia", *next(after)) for _ in added)
        self.sheets[name] = (["Mudança", "Versão", *fields], rows)

    def save(self, path: Path, version):
        if not self.sheets:
            return None
        # Tratar todo texto vindo da fonte como dado, inclusive valores iniciados por "=".
        with xlsxwriter.Workbook(path, {"constant_memory": True, "strings_to_formulas": False,
                                       "strings_to_urls": False, "tmpdir": str(path.parent)}) as book:
            header = book.add_format({"bold": True, "bg_color": "#15496F", "font_color": "#FFFFFF"})
            highlight = book.add_format({"bg_color": "#EBF5FF"})
            for name, (fields, rows) in self.sheets.items():
                sheet = book.add_worksheet(name[:31])
                sheet.freeze_panes(2, 2)
                sheet.set_column(0, len(fields) - 1, 20)
                note = f"BCB · {version} · períodos revistos · N/D indica valor ausente · unidades da fonte"
                if name in self.partial:
                    note += f" · amostra de {MAX_PER_SOURCE} registros"
                sheet.merge_range(0, 0, 0, max(len(fields) - 1, 6), note, header)
                sheet.write_row(1, 0, fields, header)
                sheet.autofilter(1, 0, 1 + len(rows), len(fields) - 1)
                for i, row in enumerate(rows, 2):
                    values = ["N/D" if pd.isna(v) else v.isoformat() if hasattr(v, "isoformat") else v for v in row]
                    sheet.write_row(i, 0, values, highlight if row[1] == "Prévia" else None)
        if path.stat().st_size > 30_000_000:
            raise ValueError("Planilha de conferência acima do tamanho permitido")
        return {"sha256": digest(path), "partial": self.partial, "sheets": list(self.sheets)}

"""O leitor de RI só deve enxergar textos de uma extração completa."""
from contextlib import nullcontext
import logging
import os
import sys
from types import SimpleNamespace

import pytest

from grandes_bancos.gdes import pdftexto


def _source(monkeypatch, tmp_path, inspect):
    pdf = tmp_path / "release.pdf"
    pdf.write_bytes(b"documento do ensaio")
    text = pdf.with_suffix(".txt")
    text.write_text("Anterior")
    os.utime(text, (1, 1))

    def pages():
        for i in range(2):
            inspect(pdf, text, i)
            yield SimpleNamespace(chars=[], bbox=(), width=1, height=1)

    page = SimpleNamespace(as_string="Receita 10")
    fake = SimpleNamespace(open=lambda path: nullcontext(SimpleNamespace(pages=pages())))
    monkeypatch.setitem(sys.modules, "pdfplumber", fake)
    monkeypatch.setitem(sys.modules, "pdfplumber.utils", SimpleNamespace(chars_to_textmap=lambda *a, **k: page))
    return pdf, text


def test_readers_keep_previous_text_until_last_page(tmp_path, monkeypatch):
    during = []
    pdf, text = _source(monkeypatch, tmp_path, lambda p, t, i: during.append(t.read_text()))
    assert pdftexto.texto(pdf) == [(1, "Receita 10"), (2, "Receita 10")]
    assert during == ["Anterior", "Anterior"]
    assert "=== p2 ===" in text.read_text()
    assert set(tmp_path.iterdir()) == {text, pdf}
    pdftexto.texto(pdf)
    assert len(during) == 2


@pytest.mark.parametrize("changed", [False, True])
def test_failure_or_changed_pdf_cannot_install_incomplete_text(tmp_path, monkeypatch, changed):
    def interrupt(pdf, text, i):
        if i == 1:
            if changed:
                pdf.write_bytes(b"outro PDF")
            else:
                raise OSError("leitura interrompida")
    pdf, text = _source(monkeypatch, tmp_path, interrupt)
    previous = logging.root.manager.disable
    with pytest.raises(RuntimeError if changed else OSError):
        pdftexto.texto(pdf)
    assert logging.root.manager.disable == previous
    assert text.read_text() == "Anterior"
    assert set(tmp_path.iterdir()) == {text, pdf}

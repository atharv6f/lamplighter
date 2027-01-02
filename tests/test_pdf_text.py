"""PDF to text: the pages in order, the cut, and the files that cannot be read."""

import asyncio
import io
import time
from pathlib import Path
from typing import cast

import pytest
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, StreamObject

from lamplighter.adapters.builtin_tools import pdf_text as pdf_module
from lamplighter.adapters.builtin_tools.pdf_text import PdfText, pdf_text
from lamplighter.ports import Failure
from tests.made_pdf import made_pdf


def read(body: bytes, most: int = 10_000, seconds: float = 30) -> PdfText | Failure:
    return asyncio.run(pdf_text(body, most, seconds, ()))


def test_each_page_stands_under_its_number_and_an_empty_one_is_left_out() -> None:
    assert read(made_pdf("Green tea", "", "Black tea", title="All  teas")) == PdfText(
        "All teas", "[Page 1]\nGreen tea\n\n[Page 3]\nBlack tea", False
    )


def test_a_run_of_blank_lines_in_a_page_becomes_one() -> None:
    down = ") Tj 0 -40 Td ("
    body = made_pdf(down.join(("Tea", " ", " ", " ", "Cup")))
    assert read(body) == PdfText("", "[Page 1]\nTea\n\nCup", False)


def test_a_pdf_of_pictures_alone_gives_an_empty_text() -> None:
    assert read(made_pdf("")) == PdfText("", "", False)


def test_the_text_is_cut_at_the_most_characters_and_says_so() -> None:
    body = made_pdf("Green tea", "Black tea")
    whole = "[Page 1]\nGreen tea\n\n[Page 2]\nBlack tea"
    assert read(body, len(whole)) == PdfText("", whole, False)
    assert read(body, len(whole) - 1) == PdfText("", whole[:-1], True)
    assert read(body, 5) == PdfText("", "[Page", True)


def test_half_a_character_from_a_broken_font_table_can_still_be_saved() -> None:
    writer = PdfWriter(clone_from=io.BytesIO(made_pdf("Tea")))
    table = StreamObject()
    table.set_data(b"beginbfchar\n<54> <D800>\nendbfchar\n")
    page = cast(DictionaryObject, writer.pages[0]["/Resources"])
    fonts = cast(DictionaryObject, page["/Font"])
    font = cast(DictionaryObject, fonts["/F1"])
    font[NameObject("/ToUnicode")] = table
    body = io.BytesIO()
    writer.write(body)
    assert read(body.getvalue()) == PdfText("", "[Page 1]\n?ea", False)


def test_a_file_that_is_no_pdf_is_a_failure_a_person_can_read() -> None:
    got = read(b"not a pdf at all")
    assert isinstance(got, Failure)
    assert got.kind == "invalid_input"
    assert got.message == (
        "The PDF could not be read. It may be broken, or need a password."
    )


def test_a_broken_page_is_named_and_the_others_are_read() -> None:
    body = made_pdf("Green tea", "Black tea")
    # The first page's text now says it is packed in a way nobody knows. The
    # change keeps every length, so the file's own table still holds.
    broken = body.replace(b"/Length 40 >>", b"/Filter /X >>", 1)
    assert broken != body
    got = read(broken)
    assert isinstance(got, PdfText)
    assert got.text.startswith("[Page 1]\n[This page could not be read: ")
    assert got.text.endswith("[Page 2]\nBlack tea")


def test_a_reader_that_takes_too_long_is_stopped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    busy = tmp_path / "busy.py"
    busy.write_text("while True: pass\n")
    monkeypatch.setattr(pdf_module, "PROGRAM", busy)
    began = time.monotonic()
    got = read(made_pdf("Green tea"), seconds=0.5)
    assert time.monotonic() - began < 10
    assert isinstance(got, Failure)
    assert got.message == "Reading the PDF ran past 0.5 seconds."

"""What the PDF program makes of each kind of page, and of a hostile file."""

# Pillow's types name numpy's, which is not installed, and pypdf's writer has
# parts without types.
# pyright: reportUnknownMemberType=false, reportUnknownArgumentType=false

import asyncio
import io
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image
from pypdf import PdfWriter

from lamplighter.adapters.pdfium_reader import PdfiumReader, reader
from lamplighter.ports import (
    MOST_IMAGE_SIDE,
    MOST_IMAGE_SQUARES,
    DrawnPage,
    Failure,
    PdfPages,
    image_squares,
)
from tests.made_pdf import SCAN, drawn_pdf, filled_form, made_pdf, words


def read(data: bytes) -> PdfPages:
    found = asyncio.run(PdfiumReader(()).read(data))
    assert isinstance(found, PdfPages), found
    return found


def drawn(data: bytes, page: int = 1) -> tuple[DrawnPage, Image.Image]:
    found = asyncio.run(PdfiumReader(()).draw(data, page))
    assert isinstance(found, DrawnPage), found
    return found, Image.open(io.BytesIO(found.image.data)).convert("L")


def refused(data: bytes) -> tuple[str, object]:
    found = asyncio.run(PdfiumReader(()).read(data))
    assert isinstance(found, Failure), found
    return found.kind, found.detail["problem"]


def test_a_pdf_with_a_password_says_so() -> None:
    writer = PdfWriter(clone_from=io.BytesIO(made_pdf("Tea")))
    writer.encrypt("made-up", algorithm="RC4-128")
    out = io.BytesIO()
    writer.write(out)
    assert refused(out.getvalue()) == ("denied", "locked")


def test_what_is_filled_in_on_a_form_is_read_and_drawn() -> None:
    form = filled_form(Name="Made Up", City="Tea Town", Phone="")
    assert read(form).texts == (
        "Form\n[Filled in: Name: Made Up]\n[Filled in: City: Tea Town]",
    )
    # Where the first field stands, on a page of 792 points.
    _, filled = drawn(form)
    _, empty = drawn(filled_form(Name="", City="Tea Town"))
    row = (0, 170 * filled.height // 792, filled.width, 192 * filled.height // 792)
    assert filled.crop(row).getextrema() != empty.crop(row).getextrema()


def test_a_page_whose_letters_have_no_meaning_is_shown_as_a_picture() -> None:
    # Its font's letters are private ones, as in many a PDF without a table
    # that says which letter each shape is.
    names = " ".join(f"/uniE0{number:02X}" for number in range(26))
    unknown = f"/Encoding << /Type /Encoding /Differences [65 {names}] >>"
    found = read(drawn_pdf(words("GREEN TEA"), font=unknown))
    assert found.texts == ("",)
    assert [page.number for page in found.drawn] == [1]


def test_a_scan_with_a_page_number_typed_on_it_gives_both() -> None:
    found = read(drawn_pdf(f"{SCAN} {words('Page 7')}"))
    assert found.texts == ("Page 7",)
    assert [page.number for page in found.drawn] == [1]


def test_a_title_page_and_an_empty_one_are_not_drawn() -> None:
    found = read(drawn_pdf(words("Green tea"), ""))
    assert (found.texts, found.drawn) == (("Green tea", ""), ())


def test_a_page_full_of_text_is_not_drawn_for_its_lines() -> None:
    lines = " ".join(
        f"BT /F1 12 Tf 72 {700 - 20 * at} Td (A made-up line of words {at}) Tj ET"
        for at in range(12)
    )
    assert read(drawn_pdf(f"{SCAN} {lines}")).drawn == ()


def test_a_word_broken_at_the_end_of_a_line_keeps_its_hyphen() -> None:
    page = "BT /F1 12 Tf 72 720 Td (a well-) Tj 0 -14 Td (known tea) Tj ET"
    assert read(drawn_pdf(page)).texts == ("a well-known tea",)


def test_a_page_is_drawn_as_it_looks() -> None:
    # The square is grey, from 100 to 400 points across and 100 to 600 up.
    _, picture = drawn(drawn_pdf(SCAN))
    across, down = picture.width / 612, picture.height / 792
    assert picture.getpixel((int(250 * across), int(450 * down))) in range(125, 131)
    assert picture.getpixel((int(50 * across), int(450 * down))) == 255


@pytest.mark.parametrize("box", ["0 0 14400 14400", "0 0 9 9", "0 0 3000 4"])
def test_a_page_of_any_size_is_drawn_within_the_limits(box: str) -> None:
    found, _ = drawn(drawn_pdf(SCAN, box=box))
    for image in (found.image, found.large):
        assert min(image.width, image.height) >= 28
        assert max(image.width, image.height) <= MOST_IMAGE_SIDE
        assert image_squares(image.width, image.height) <= MOST_IMAGE_SQUARES


def test_a_broken_page_does_not_lose_the_others() -> None:
    data = made_pdf("Green tea", "Black tea")
    # The second page's entry is no page any more, at the same length.
    at = data.rindex(b"/Type /Page ")
    broken = data[:at] + b"/Type /Nope " + data[at + 12 :]
    texts = read(broken.replace(b"[4 0 R 6 0 R]", b"[4 0 R 9 0 R]")).texts
    assert texts[0] == "Green tea" and len(texts) == 2 and texts[1] == ""


def test_too_much_text_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(reader, "MOST_PDF_CHARS", 12)
    assert read(made_pdf("Green", "Tea")).texts == ("Green", "Tea")
    assert refused(made_pdf("Green tea", "Black tea")) == (
        "too_large",
        "too_much_text",
    )


def stand_in(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: str) -> None:
    """Put a made-up program where the PDF program is."""
    program = tmp_path / "stand_in.py"
    program.write_text(f"import json, os, signal, sys, time\n{code}\n")
    monkeypatch.setattr(reader, "CHILD", program)


def says(texts: object, pictures: object) -> str:
    return f"print(json.dumps({{'texts': {texts!r}, 'pictures': {pictures!r}}}))"


HUGE = {"width": 9000, "height": 50, "bytes": 3}
SMALL = {"width": 50, "height": 50, "bytes": 3}


@pytest.mark.parametrize(
    ("code", "kind", "problem"),
    [
        # As the real program ends itself, and as a crash in PDFium ends it.
        ("os.kill(os.getpid(), signal.SIGALRM)", "invalid_input", "too_slow"),
        ("os.kill(os.getpid(), signal.SIGSEGV)", "invalid_input", "damaged"),
        ("os.kill(os.getpid(), signal.SIGKILL)", "unavailable", "program_failed"),
        ("sys.exit('made up ' * 100_000)", "unavailable", "program_failed"),
        ("print('no header')", "unavailable", "program_failed"),
        ("print('[' * 1_000_000)", "unavailable", "program_failed"),
        ('print(\'{"problem": "made_up"}\')', "unavailable", "program_failed"),
        (says([7], []), "unavailable", "program_failed"),
        (says(["a\fb"], []), "unavailable", "program_failed"),
        (says(["\ud800"], []), "unavailable", "program_failed"),
        (says(["a"], [{"page": 1}]), "unavailable", "program_failed"),
        (
            says(["a"], [{"page": 1, "sizes": [HUGE, SMALL]}]),
            "unavailable",
            "program_failed",
        ),
        (
            says(["a"], [{"page": 1, "sizes": [SMALL, SMALL]}]),
            "unavailable",
            "program_failed",
        ),
    ],
)
def test_a_program_that_fails_or_lies_gives_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: str, kind: str, problem: str
) -> None:
    stand_in(tmp_path, monkeypatch, code)
    found = asyncio.run(PdfiumReader(()).read(made_pdf("Tea")))
    assert isinstance(found, Failure), found
    assert (found.kind, found.detail["problem"]) == (kind, problem)
    # What the program says ends up in the log, so it is kept short.
    assert len(str(found.detail)) < 300


def test_a_picture_of_another_page_is_not_taken_for_the_one_asked_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stand_in(tmp_path, monkeypatch, says([], []))
    found = asyncio.run(PdfiumReader(()).draw(made_pdf("Tea"), 1))
    assert isinstance(found, Failure) and found.kind == "unavailable"


def test_a_cancelled_call_leaves_no_program_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started = tmp_path / "pid"
    stand_in(
        tmp_path,
        monkeypatch,
        f"open({str(started)!r}, 'w').write(str(os.getpid())); time.sleep(60)",
    )

    async def cancelled() -> int:
        call = asyncio.ensure_future(PdfiumReader(()).read(made_pdf("Tea")))
        while not (started.exists() and started.read_text()):
            await asyncio.sleep(0.01)
        call.cancel()
        with pytest.raises(asyncio.CancelledError):
            await call
        return int(started.read_text())

    with pytest.raises(ProcessLookupError):
        os.kill(asyncio.run(cancelled()), 0)


def test_the_program_ends_itself_when_its_time_is_up() -> None:
    limits = {
        "seconds": 1,
        "chars": 9,
        "drawn": 1,
        "side": 99,
        "squares": 9,
        "page_squares": 9,
        "square": 28,
    }
    command = [sys.executable, "-I", str(reader.CHILD), json.dumps(limits)]
    # Its input never ends, as a PDF made to take forever never does.
    with subprocess.Popen(command, stdin=subprocess.PIPE) as program:
        assert program.wait(timeout=10) == -signal.SIGALRM

"""What is read of a file you add, by what its bytes are."""

import asyncio
from dataclasses import replace

import pytest

from lamplighter.adapters import FakePdfReader, fake_word_file, fake_workbook
from lamplighter.adapters.in_memory import InMemoryBlobStore
from lamplighter.core import kept_file
from lamplighter.core.kept_file import (
    EMPTY,
    NO_WORDS,
    NOT_TAKEN,
    TOO_LARGE,
    TOO_MUCH_TEXT,
    keep_file,
    keep_page,
    plain_name,
)
from lamplighter.ports import (
    AttachedFile,
    Failure,
    ImagePart,
    PageStart,
    PdfPages,
)
from tests.file_readers import FAKE_READERS
from tests.made_pdf import SCAN, drawn_pdf, made_pdf, words


def kept(
    data: bytes, name: str = "tea.pdf", blobs: InMemoryBlobStore | None = None
) -> AttachedFile | Failure:
    store = blobs or InMemoryBlobStore(1_000_000)
    return asyncio.run(keep_file(FAKE_READERS, store, name, data))


def read(data: bytes) -> tuple[str, str]:
    """Give the kind of the file and the text kept of it."""
    blobs = InMemoryBlobStore(1_000_000)
    file = kept(data, blobs=blobs)
    assert isinstance(file, AttachedFile), file
    text = asyncio.run(blobs.get(file.text))
    assert isinstance(text, bytes)
    assert file.characters == len(text.decode())
    return file.kind, text.decode()


def refused(data: bytes) -> tuple[str, str]:
    found = kept(data)
    assert isinstance(found, Failure), found
    return found.kind, found.message


def test_a_pdf_keeps_its_text_by_page_and_pictures_of_its_scans() -> None:
    blobs = InMemoryBlobStore(1_000_000)
    data = drawn_pdf(words("Green tea"), SCAN)
    file = kept(data, "/made/up/tea.pdf", blobs)
    assert isinstance(file, AttachedFile), file
    assert (file.name, file.kind, file.pages) == ("tea.pdf", "pdf", 2)
    text = asyncio.run(blobs.get(file.text))
    assert text == b"[Page 1]\nGreen tea\n\n[Page 2, no text]\n\n"
    assert asyncio.run(blobs.get(file.original)) == data
    (scan,) = file.pictures
    assert (scan.page, scan.image.width, scan.image.height) == (2, 644, 836)
    # The large one is there for a closer look.
    assert scan.image.original is not None
    assert scan.image.original.sha256 in blobs.by_hash
    assert scan.image.handle.sha256 in blobs.by_hash


def test_a_long_pdf_says_where_some_of_its_pages_start() -> None:
    blobs = InMemoryBlobStore(1_000_000)
    file = kept(made_pdf(*(f"Tea {page}" for page in range(1, 46))), blobs=blobs)
    assert isinstance(file, AttachedFile), file
    assert [start.page for start in file.starts] == list(range(1, 46, 3))
    text = asyncio.run(blobs.get(file.text))
    assert isinstance(text, bytes)
    for start in file.starts:
        assert text.decode()[start.offset :].startswith(f"[Page {start.page}]\n")
    assert file.starts[0] == PageStart(1, 0)


@pytest.mark.parametrize(
    ("data", "text"),
    [
        (b"a,b\r\n1,2\r\n", "a,b\n1,2\n"),
        ("Grüner Tee, 緑茶".encode(), "Grüner Tee, 緑茶"),
        ("\ufeffTee".encode(), "Tee"),
        ("Grüner Tee".encode("utf-16"), "Grüner Tee"),
        ("Grüner Tee – 2 €".encode("cp1252"), "Grüner Tee – 2 €"),
        (b"\x1b[31mred\x1b[0m log line", "\x1b[31mred\x1b[0m log line"),
        (b"How a file starts: %PDF-1.4", "How a file starts: %PDF-1.4"),
    ],
    ids=["csv", "utf-8", "its mark", "utf-16", "windows", "colours", "about pdfs"],
)
def test_text_is_read_whatever_program_wrote_it(data: bytes, text: str) -> None:
    assert read(data) == ("text", text)


def test_a_pdf_with_other_bytes_before_it_is_still_a_pdf() -> None:
    class Any(FakePdfReader):
        async def read(self, data: bytes) -> PdfPages | Failure:
            return PdfPages(("Tea",), ())

    blobs = InMemoryBlobStore(1_000)
    data = b"\0\1 junk " + made_pdf("Tea")
    file = asyncio.run(keep_file(replace(FAKE_READERS, pdfs=Any()), blobs, "tea", data))
    assert isinstance(file, AttachedFile) and file.kind == "pdf"


@pytest.mark.parametrize(
    "data",
    [
        b"\x1f\x8b\x08\x00\x00\x00\x00\x00 packed",
        b"PK\x03\x04\x14\x00 a made-up document",
        b"\x89PNG\r\n\x1a\n\x00\x00",
        b"text and then \0 a zero byte",
        b"\x81\x8d not a letter of any kind",
    ],
)
def test_what_is_no_text_is_refused_with_what_is_taken(data: bytes) -> None:
    assert refused(data) == ("invalid_input", NOT_TAKEN)


def test_an_empty_a_large_and_a_damaged_file_each_say_why(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert refused(b"") == ("invalid_input", EMPTY)
    assert refused(b"%PDF-1.4 cut off")[1].startswith("This PDF is damaged")
    monkeypatch.setattr(kept_file, "MOST_FILE_CHARS", 3)
    assert read(b"Tea") == ("text", "Tea")
    assert refused(b"Teas") == ("too_large", TOO_MUCH_TEXT)
    monkeypatch.setattr(kept_file, "MOST_FILE_BYTES", 3)
    assert refused(b"Teas") == ("too_large", TOO_LARGE)


def test_a_store_that_fails_is_no_fault_of_the_file() -> None:
    for data in (b"Some tea, then.", drawn_pdf(SCAN), made_pdf("Tea")):
        found = kept(data, blobs=InMemoryBlobStore(10))
        assert isinstance(found, Failure), data
        assert found.source != "kept_file"


@pytest.mark.parametrize(
    ("name", "plain"),
    [
        ("notes.txt", "notes.txt"),
        ("/Users/made-up/notes.txt", "notes.txt"),
        ("a\nb\tc.txt", "a b c.txt"),
        ("tea\u202efdp.exe", "tea fdp.exe"),
        ("half \ud800.txt", "half  .txt"),
        ("", "file"),
        ("\n", "file"),
        ("x" * 300, "x" * 255),
    ],
)
def test_a_name_is_one_line_without_its_folder(name: str, plain: str) -> None:
    assert plain_name(name) == plain


def test_a_page_is_kept_as_an_image_with_a_large_one_behind_it() -> None:
    blobs = InMemoryBlobStore(1_000_000)
    file = kept(made_pdf("Green tea", "Black tea"), blobs=blobs)
    assert isinstance(file, AttachedFile), file
    assert file.pictures == ()
    page = asyncio.run(keep_page(FakePdfReader(), blobs, file, 2))
    assert isinstance(page, ImagePart), page
    assert page.original is not None and page.original.sha256 in blobs.by_hash
    assert page.handle.sha256 in blobs.by_hash
    none = asyncio.run(keep_page(FakePdfReader(), blobs, file, 3))
    assert isinstance(none, Failure) and none.kind == "invalid_input"
    blobs.by_hash.clear()
    gone = asyncio.run(keep_page(FakePdfReader(), blobs, file, 2))
    assert isinstance(gone, Failure) and gone.kind == "fatal"


def test_an_excel_file_is_kept_with_its_cells_as_text() -> None:
    blobs = InMemoryBlobStore(1_000_000)
    data = fake_workbook(("Teas", [["Tea", "Cups"], ["Oolong", 3]]))
    file = kept(data, "/made/up/Teas.XLSX", blobs)
    assert isinstance(file, AttachedFile), file
    assert (file.name, file.kind, file.pages) == ("Teas.XLSX", "workbook", None)
    text = asyncio.run(blobs.get(file.text))
    assert isinstance(text, bytes)
    assert text == b"Tab Teas:\nrow,A,B\n1,Tea,Cups\n2,Oolong,3"
    assert file.characters == len(text)
    assert asyncio.run(blobs.get(file.original)) == data


@pytest.mark.parametrize(
    ("data", "name", "why"),
    [
        # An archive is a zip too.
        (fake_workbook(("Teas", [["Tea"]])), "tea.zip", NOT_TAKEN),
        (fake_workbook(("Teas", [])), "tea.xlsx", EMPTY),
        (b"PK\x03\x04 junk", "tea.xlsx", "This Excel file is damaged."),
    ],
)
def test_an_excel_file_that_gives_nothing_says_why(
    data: bytes, name: str, why: str
) -> None:
    found = kept(data, name)
    assert isinstance(found, Failure), found
    assert (found.kind, found.message) == ("invalid_input", why)


def test_a_word_file_is_kept_with_its_words_as_a_document_is_written() -> None:
    blobs = InMemoryBlobStore(1_000_000)
    data = fake_word_file("# Boat trip", "Take the red boat.")
    file = kept(data, "/made/up/Trip.DOCX", blobs)
    assert isinstance(file, AttachedFile), file
    assert (file.name, file.kind, file.pages) == ("Trip.DOCX", "word", None)
    assert asyncio.run(blobs.get(file.text)) == b"# Boat trip\n\nTake the red boat."
    assert asyncio.run(blobs.get(file.original)) == data


def test_the_model_is_told_what_of_a_word_file_it_does_not_see() -> None:
    blobs = InMemoryBlobStore(1_000_000)
    file = kept(fake_word_file("A boat.", left_out=("pictures",)), "a.docx", blobs)
    assert isinstance(file, AttachedFile), file
    text = asyncio.run(blobs.get(file.text))
    assert text == b"A boat.\n\n[Not shown here: pictures]"


@pytest.mark.parametrize(
    ("data", "why"),
    [
        (fake_word_file(), EMPTY),
        (fake_word_file(left_out=("pictures",)), NO_WORDS),
        (b"PK\x03\x04 junk", "This Word file is damaged."),
    ],
)
def test_a_word_file_that_gives_nothing_says_why(data: bytes, why: str) -> None:
    found = kept(data, "tea.docx")
    assert isinstance(found, Failure), found
    assert (found.kind, found.message) == ("invalid_input", why)


def test_an_office_file_with_too_much_text_is_not_kept(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(kept_file, "MOST_FILE_CHARS", 10)
    found = kept(fake_workbook(("Teas", [["Tea"]])), "tea.xlsx")
    assert isinstance(found, Failure) and found.message == TOO_MUCH_TEXT
    found = kept(fake_word_file("Eleven signs"), "tea.docx")
    assert isinstance(found, Failure) and found.message == TOO_MUCH_TEXT

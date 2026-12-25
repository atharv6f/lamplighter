"""The promises of the PDF reader's port, checked on the fake and the adapter."""

import asyncio
import io

import pytest
from PIL import Image

from lamplighter.adapters import FakePdfReader
from lamplighter.adapters.pdfium_reader import PdfiumReader
from lamplighter.ports import (
    MOST_DRAWN_PAGES,
    MOST_IMAGE_SIDE,
    MOST_IMAGE_SQUARES,
    MOST_PAGE_SQUARES,
    MOST_PDF_BYTES,
    DrawnPage,
    Failure,
    PdfPages,
    PdfReader,
    image_squares,
)
from tests.made_pdf import SCAN, drawn_pdf, made_pdf, words


@pytest.fixture(params=["fake", "pdfium"])
def reader(request: pytest.FixtureRequest) -> PdfReader:
    return FakePdfReader() if request.param == "fake" else PdfiumReader(())


def pages_of(reader: PdfReader, data: bytes) -> PdfPages:
    found = asyncio.run(reader.read(data))
    assert isinstance(found, PdfPages), found
    return found


def test_each_page_gives_its_text_and_none_is_left_out(reader: PdfReader) -> None:
    found = pages_of(reader, made_pdf("Green tea", "", "Black tea"))
    assert found == PdfPages(("Green tea", "", "Black tea"), ())


def test_a_page_with_a_drawing_and_no_text_is_drawn(reader: PdfReader) -> None:
    found = pages_of(reader, drawn_pdf(words("Tea"), SCAN, "", SCAN))
    assert found.texts == ("Tea", "", "", "")
    assert [page.number for page in found.drawn] == [2, 4]


def test_only_the_first_pages_without_text_are_drawn(reader: PdfReader) -> None:
    found = pages_of(reader, drawn_pdf(*[SCAN] * (MOST_DRAWN_PAGES + 2)))
    assert len(found.texts) == MOST_DRAWN_PAGES + 2
    drawn = [page.number for page in found.drawn]
    assert drawn == list(range(1, MOST_DRAWN_PAGES + 1))


def test_any_page_can_be_drawn_within_the_sizes_a_model_takes(
    reader: PdfReader,
) -> None:
    found = asyncio.run(reader.draw(made_pdf("Green tea", "Black tea"), 2))
    assert isinstance(found, DrawnPage), found
    assert found.number == 2
    for image, squares in (
        (found.image, MOST_PAGE_SQUARES),
        (found.large, MOST_IMAGE_SQUARES),
    ):
        assert image_squares(image.width, image.height) <= squares
        assert max(image.width, image.height) <= MOST_IMAGE_SIDE
        opened = Image.open(io.BytesIO(image.data))
        assert opened.size == (image.width, image.height)
        assert opened.get_format_mimetype() == image.media_type
    assert found.large.width > found.image.width


@pytest.mark.parametrize("page", [0, 3])
def test_a_page_the_pdf_does_not_have_is_refused(reader: PdfReader, page: int) -> None:
    found = asyncio.run(reader.draw(made_pdf("Green tea", "Black tea"), page))
    assert isinstance(found, Failure) and found.kind == "invalid_input"


def test_the_same_bytes_give_the_same_pages(reader: PdfReader) -> None:
    data = drawn_pdf(words("Tea"), SCAN)
    assert pages_of(reader, data) == pages_of(reader, data)


def test_bytes_that_are_no_pdf_are_refused(reader: PdfReader) -> None:
    for data in (b"", b"made-up text", b"%PDF-1.7 made up"):
        for found in (reader.read(data), reader.draw(data, 1)):
            refused = asyncio.run(found)
            assert isinstance(refused, Failure), refused
            assert (refused.kind, refused.effect) == ("invalid_input", "none")


def test_a_file_too_large_is_refused(reader: PdfReader) -> None:
    found = asyncio.run(reader.read(b"\0" * (MOST_PDF_BYTES + 1)))
    assert isinstance(found, Failure) and found.kind == "too_large"


def test_pdfs_read_at_the_same_time_each_give_their_own(reader: PdfReader) -> None:
    async def all_of_them() -> list[PdfPages | Failure]:
        names = ("One", "Two", "Three", "Four")
        return await asyncio.gather(*(reader.read(made_pdf(name)) for name in names))

    texts = [
        found.texts[0] if isinstance(found, PdfPages) else found
        for found in asyncio.run(all_of_them())
    ]
    assert texts == ["One", "Two", "Three", "Four"]

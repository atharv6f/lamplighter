"""The promises of the Word reader's port, checked on the fake and the adapter."""

import asyncio
from collections.abc import Callable

import pytest
from docx.document import Document

from lamplighter.adapters import FakeWordReader, fake_word_file
from lamplighter.adapters.docx_reader import DocxReader
from lamplighter.ports import MOST_WORD_BYTES, Failure, ReadWordFile, WordReader
from tests.made_word_file import word_file

type Made = tuple[WordReader, Callable[..., bytes]]


def _real(*lines: str) -> bytes:
    def write(file: Document) -> None:
        for line in lines:
            text = line.removeprefix("# ")
            file.add_paragraph(text, "Normal" if text == line else "Heading 1")

    return word_file(write)


@pytest.fixture(params=["fake", "docx"])
def made(request: pytest.FixtureRequest) -> Made:
    if request.param == "fake":
        return FakeWordReader(), fake_word_file
    return DocxReader(()), _real


def read(reader: WordReader, data: bytes) -> ReadWordFile:
    found = asyncio.run(reader.read(data))
    assert isinstance(found, ReadWordFile), found
    return found


def test_headings_and_paragraphs_are_given_in_their_order(made: Made) -> None:
    reader, write = made
    found = read(reader, write("# Tea", "It is green.", "It is hot."))
    assert [(part.kind, part.words) for part in found.parts] == [
        ("heading", "Tea"),
        ("paragraph", "It is green."),
        ("paragraph", "It is hot."),
    ]
    assert found.parts[0].settings == {"level": 1}
    assert found.left_out == ()


def test_the_same_bytes_give_the_same_parts(made: Made) -> None:
    reader, write = made
    data = write("# Tea", "It is green.")
    assert read(reader, data) == read(reader, data)


def test_bytes_that_are_no_word_file_are_refused(made: Made) -> None:
    reader, _ = made
    found = asyncio.run(reader.read(b"PK\x03\x04 junk"))
    assert isinstance(found, Failure) and found.kind == "invalid_input"


def test_a_file_too_large_is_refused(made: Made) -> None:
    reader, _ = made
    found = asyncio.run(reader.read(b" " * (MOST_WORD_BYTES + 1)))
    assert isinstance(found, Failure) and found.kind == "too_large"

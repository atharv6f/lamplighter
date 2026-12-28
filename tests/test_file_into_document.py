"""A document made from a Word file you added to a chat."""

import asyncio
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from lamplighter.adapters import fake_word_file
from lamplighter.adapters.markdown_documents import MarkdownDocuments
from lamplighter.core import artifact_run_spec
from lamplighter.core.artifact_replies import NOT_FROM_FILE
from lamplighter.core.file_into_document import NOT_WORD
from lamplighter.core.kept_file import keep_file
from lamplighter.ports import (
    ArtifactAt,
    ArtifactForm,
    ArtifactType,
    AttachedFile,
    JsonValue,
    ToolCallPart,
)
from tests.artifact_chat import ArtifactChat, call, open_chat, plain_text
from tests.file_readers import FAKE_READERS

TRIP = fake_word_file("# Boat trip", "Take the red boat.", left_out=("pictures",))


class Slides(MarkdownDocuments):
    """A form of a type that no file makes."""

    @property
    def type(self) -> ArtifactType:
        return "slides"


@pytest.fixture
def chat(tmp_path: Path) -> Iterator[ArtifactChat]:
    opened = open_chat(tmp_path)
    yield opened
    opened.world.connection.close()


def added(chat: ArtifactChat, data: bytes, name: str) -> AttachedFile:
    file = asyncio.run(keep_file(FAKE_READERS, chat.loop.blobs, name, data))
    assert isinstance(file, AttachedFile), file
    return file


def from_file(number: int = 1, **more: JsonValue) -> ToolCallPart:
    return call("make_artifact", **{"type": "document", "file": number, **more})


def documents(chat: ArtifactChat) -> list[ArtifactAt]:
    heads = asyncio.run(chat.world.library.all(True))
    assert isinstance(heads, tuple), heads
    found = [asyncio.run(chat.world.library.get(each.artifact_id)) for each in heads]
    return [each for each in found if isinstance(each, ArtifactAt)]


def test_a_word_file_becomes_a_document_with_every_word(chat: ArtifactChat) -> None:
    file = added(chat, TRIP, "Our trip.docx")
    (result,) = chat.run(from_file(), files=[file])
    (made,) = documents(chat)
    assert (made.head.title, made.head.type) == ("Our trip", "document")
    assert [(part.kind, part.body["runs"]) for part in made.parts] == [
        ("heading", [{"text": "Boat trip"}]),
        ("paragraph", [{"text": "Take the red boat."}]),
    ]
    said = plain_text(result)
    assert "All the text of Our trip.docx is in it." in said
    assert "- Not brought along: pictures." in said
    # The file is still what it was.
    assert asyncio.run(chat.loop.blobs.get(file.original)) == TRIP


def test_what_a_word_file_says_is_text_from_outside(chat: ArtifactChat) -> None:
    (result,) = chat.run(from_file(), files=[added(chat, TRIP, "Trip.docx")])
    (made,) = documents(chat)
    assert made.head.outside and result["outside"] is True


def test_the_model_is_not_asked_to_check_the_words_of_a_file(
    chat: ArtifactChat,
) -> None:
    long = fake_word_file("# Boats", *("Take the red boat home." for _ in range(50)))
    (result,) = chat.run(from_file(), files=[added(chat, long, "Boats.docx")])
    assert "Before you answer" not in plain_text(result)


def test_a_text_file_makes_no_document(chat: ArtifactChat) -> None:
    (result,) = chat.run(from_file(), files=[added(chat, b"Dear Sam", "letter.txt")])
    assert plain_text(result) == f"Nothing was made. {NOT_WORD}"
    assert documents(chat) == []


def test_a_type_that_no_file_makes_says_so(chat: ArtifactChat) -> None:
    parts = chat.loop.artifacts
    assert parts is not None
    forms: dict[ArtifactType, ArtifactForm] = {**parts.forms, "slides": Slides()}
    chat.loop.artifacts = replace(parts, forms=forms)
    chat = replace(chat, spec=artifact_run_spec(chat.spec, forms))
    (result,) = chat.run(from_file(type="slides"), files=[added(chat, TRIP, "a.docx")])
    assert plain_text(result) == f"Nothing was made. {NOT_FROM_FILE}"

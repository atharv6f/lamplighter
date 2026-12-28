"""The Word file the app gets of a document."""

import base64
import dataclasses
import io
import json
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import docx
import pytest

from lamplighter.adapters import AppDiagramLayout
from lamplighter.adapters.sqlite import SqliteEventLog
from lamplighter.adapters.word_documents import WordDocuments
from lamplighter.app.link import OwnParts
from lamplighter.app.link.artifact_files import FileMakers, MakeFile, artifact_file
from lamplighter.app.link.artifacts import ArtifactParts
from lamplighter.app.link.wire_artifact_files import WordSource
from lamplighter.app.readers import ArtifactReader
from lamplighter.core.artifact_changes import part_ids
from lamplighter.ports import (
    LAST,
    AddPart,
    ArtifactAt,
    Failure,
    FailureKind,
    JsonObject,
)
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import ArtifactFileParams, ArtifactFileReturns
from tests.artifact_kit import ARTIFACT, World, new, open_world, part_id
from tests.documents.kit import FORM, drafts
from tests.link.test_notices import context_of
from tests.sqlite.helpers import run
from tests.things_kit import things_with


async def the_app(artifact_id: str, version: int) -> str:
    assert (artifact_id, version) == (ARTIFACT, 2), "asked only for a diagram"
    place: JsonObject = {"width": 100, "height": 50, "items": []}
    return json.dumps({part_id(3): place})


async def no_app(artifact_id: str, version: int) -> Failure:
    return Failure("unavailable", "none", "Closed.", "made_up")


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    opened = open_world(tmp_path)
    parts = FORM.read("# Picnic\n\nMeet at noon.", part_ids(part_id))
    assert isinstance(parts, tuple)
    made = dataclasses.replace(new(*parts), type="document", title="Picnic: May")
    assert not isinstance(run(opened.store.make(made)), Failure)
    yield opened
    opened.connection.close()


def asked_for(world: World, make: MakeFile) -> ArtifactFileReturns | Refusal | Failure:
    makers = FileMakers({("document", "word"): make})
    things = things_with({"artifact": ArtifactReader(world.library)})
    context = dataclasses.replace(
        context_of(SqliteEventLog(world.connection, {}, 200_000)),
        own=OwnParts([things, ArtifactParts(world.library), makers]),
    )
    asked = ArtifactFileParams(artifact=ARTIFACT, as_="word", offset=None)
    return run(artifact_file(context, asked))


def test_a_document_is_given_as_a_word_file(world: World) -> None:
    source = WordSource(WordDocuments(), AppDiagramLayout(the_app))
    found = asked_for(world, source.word)
    assert isinstance(found, ArtifactFileReturns), found
    assert found.name == "Picnic May.docx"
    opened = docx.Document(io.BytesIO(base64.b64decode(found.base64)))
    assert "Meet at noon." in [each.text for each in opened.paragraphs]


@pytest.mark.parametrize(
    "kind", ["unavailable", "timeout", "invalid_input", "too_large"]
)
def test_a_file_that_can_not_be_made_now_is_refused_and_ends_nothing(
    world: World, kind: FailureKind
) -> None:
    async def none(at: ArtifactAt, today: date) -> Failure:
        return Failure(kind, "none", "Closed.", "made_up")

    found = asked_for(world, none)
    assert isinstance(found, Refusal)
    assert found.reason == "file_not_made"


def test_a_fault_of_the_store_stays_a_fault(world: World) -> None:
    fault = Failure("fatal", "none", "Damaged.", "made_up")

    async def none(at: ArtifactAt, today: date) -> Failure:
        return fault

    assert asked_for(world, none) == fault


def test_the_word_file_is_the_same_on_another_day(world: World) -> None:
    source = WordSource(WordDocuments(), AppDiagramLayout(the_app))
    first = run(source.word(world.now(), date(2026, 1, 1)))
    assert first == run(source.word(world.now(), date(2027, 1, 1)))


def test_a_diagram_is_placed_by_the_app_and_without_it_there_is_no_file(
    world: World,
) -> None:
    diagram = 'title: Way\n{"boxes": [{"id": "a", "text": "Start"}]}'
    draft = drafts(f"```diagram\n{diagram}\n```")[0]
    add = AddPart(part_id(3), draft.kind, None, LAST, draft.body, draft.words)
    saved = world.change(add)
    assert not isinstance(saved, Failure), saved
    at = world.now()
    source = WordSource(WordDocuments(), AppDiagramLayout(the_app))
    file = run(source.word(at, date(2026, 1, 1)))
    assert isinstance(file, bytes)
    assert "Way" in [each.text for each in docx.Document(io.BytesIO(file)).paragraphs]
    closed = WordSource(WordDocuments(), AppDiagramLayout(no_app))
    assert run(closed.word(at, date(2026, 1, 1))) == run(no_app(ARTIFACT, 2))


def test_a_diagram_that_can_not_be_drawn_needs_no_app(world: World) -> None:
    draft = drafts("```diagram\nno board\n```")[0]
    world.change(AddPart(part_id(3), draft.kind, None, LAST, draft.body, draft.words))
    closed = WordSource(WordDocuments(), AppDiagramLayout(no_app))
    assert isinstance(run(closed.word(world.now(), date(2026, 1, 1))), bytes)

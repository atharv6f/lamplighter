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
from lamplighter.app.link.artifact_files import FileMakers, artifact_file
from lamplighter.app.link.artifacts import ArtifactParts
from lamplighter.app.link.wire_artifact_files import WordSource
from lamplighter.app.readers import ArtifactReader
from lamplighter.core.artifact_changes import part_ids
from lamplighter.ports import LAST, AddPart, Failure, JsonObject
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


def test_a_document_is_given_as_a_word_file(world: World) -> None:
    makers = FileMakers(
        {
            ("document", "word"): WordSource(
                WordDocuments(), AppDiagramLayout(the_app)
            ).word
        }
    )
    things = things_with({"artifact": ArtifactReader(world.library)})
    context = dataclasses.replace(
        context_of(SqliteEventLog(world.connection, {}, 200_000)),
        own=OwnParts([things, ArtifactParts(world.library), makers]),
    )
    asked = ArtifactFileParams(artifact=ARTIFACT, as_="word", offset=None)
    found = run(artifact_file(context, asked))
    assert isinstance(found, ArtifactFileReturns), found
    assert found.name == "Picnic May.docx"
    opened = docx.Document(io.BytesIO(base64.b64decode(found.base64)))
    assert "Meet at noon." in [each.text for each in opened.paragraphs]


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

"""The read of an artifact, on the real stores: the app joins its pieces."""

import dataclasses
import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from lamplighter.adapters.owner_rpc import line_of
from lamplighter.adapters.sqlite import SqliteArtifactLibrary, SqliteEventLog
from lamplighter.app.link import OwnParts
from lamplighter.app.link.artifacts import (
    MOST_PIECE_CHARS,
    ArtifactParts,
    artifact_get,
)
from lamplighter.app.link.wire_artifacts import wire_artifacts
from lamplighter.app.link.wiring import WIRES
from lamplighter.app.readers import ArtifactReader
from lamplighter.ports import AddPart, ArtifactAt, ArtifactLibrary, Failure, SetLook
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import FRAME_BYTES, Refusal
from lamplighter.ports.owner_records import (
    Artifact,
    ArtifactGetParams,
    ArtifactGetReturns,
    ArtifactLook,
)
from lamplighter.ports.owner_wire import to_wire
from tests.artifact_kit import ARTIFACT, WARM, YOU, World, open_world, part_id, text
from tests.link.test_notices import context_of
from tests.port_counter import STORE_FAILURE
from tests.sqlite.helpers import run
from tests.things_kit import things_with


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    opened = open_world(tmp_path)
    yield opened
    opened.connection.close()


def ask(
    world: World,
    artifact: str = ARTIFACT,
    version: int | None = None,
    offset: int | None = None,
    library: ArtifactLibrary | None = None,
) -> ArtifactGetReturns | Refusal | Failure:
    reads = library or world.library
    things = things_with({"artifact": ArtifactReader(world.library)})
    context = dataclasses.replace(
        context_of(SqliteEventLog(world.connection, {}, 200_000)),
        own=OwnParts([things, ArtifactParts(reads)]),
    )
    params = ArtifactGetParams(artifact=artifact, version=version, offset=offset)
    return run(artifact_get(context, params))


def got(found: ArtifactGetReturns | Refusal | Failure) -> ArtifactGetReturns:
    assert isinstance(found, ArtifactGetReturns), found
    return found


def refused(found: ArtifactGetReturns | Refusal | Failure) -> str | None:
    assert isinstance(found, Refusal), found
    return found.reason


def test_an_artifact_comes_with_its_look_and_its_parts_in_order(world: World) -> None:
    world.make(
        AddPart(
            part_id(1),
            "heading",
            None,
            "last",
            {"text": "Où?"},
            "Où?",
            "Top",
            {"level": 2},
        ),
        text(2, "Bring a rug.", parent=part_id(1)),
    )
    found = got(ask(world))
    assert found.artifact == Artifact(
        id=ARTIFACT,
        type="document",
        title="Picnic plan",
        private=False,
        outside=False,
        version=1,
    )
    assert (found.version, found.next_offset) == (1, None)
    assert found.look == ArtifactLook(
        name="Plain",
        page_color="#ffffff",
        text_color="#111111",
        quiet_color="#777777",
        accent_color="#3355cc",
        heading_font="Avenir Next",
        text_font="Georgia",
        heading_size=22,
        text_size=12,
        spacing="normal",
        corners=6,
    )
    assert json.loads(found.parts) == [
        {
            "id": part_id(1),
            "kind": "heading",
            "parent": None,
            "name": "Top",
            "settings": {"level": 2},
            "body": {"text": "Où?"},
        },
        {
            "id": part_id(2),
            "kind": "text",
            "parent": part_id(1),
            "name": "",
            "settings": {},
            "body": {"md": "Bring a rug."},
        },
    ]


def test_an_earlier_version_is_given_beside_what_the_artifact_is_now(
    world: World,
) -> None:
    world.make(text(1, "Lunch at one."))
    world.saved(SetLook(1, WARM))
    world.saved(text(2, "Bring a rug."))
    first = got(ask(world, version=1))
    assert (first.version, first.artifact.version) == (1, 3)
    assert first.look.name == "Plain"
    assert len(json.loads(first.parts)) == 1
    newest = got(ask(world))
    assert (newest.version, newest.look.name) == (3, "Warm")
    assert len(json.loads(newest.parts)) == 2
    assert refused(ask(world, version=4)) == "no_such"
    assert refused(ask(world, version=0)) == "no_such"


def test_a_long_artifact_comes_in_pieces_that_join(world: World) -> None:
    # The characters that take the most room on the link: each is 4 bytes.
    words = "🧺" * 4_900
    baskets = [{"md": words}] * 120
    world.make(
        *(
            AddPart(part_id(number), "text", None, "last", body)
            for number, body in enumerate(baskets)
        )
    )
    pieces: list[str] = []
    offset: int | None = 0
    while offset is not None:
        piece = got(ask(world, version=1, offset=offset))
        assert len(line_of({"id": 1, "result": to_wire(piece)})) < FRAME_BYTES
        pieces.append(piece.parts)
        offset = piece.next_offset
    assert len(pieces) > 2
    assert {len(piece) for piece in pieces[:-1]} == {MOST_PIECE_CHARS}
    parts: list[dict[str, JsonValue]] = json.loads("".join(pieces))
    assert [part["body"] for part in parts] == baskets


def test_an_offset_outside_the_parts_is_refused(world: World) -> None:
    world.make(text(1, "Lunch at one."))
    end = len(got(ask(world)).parts)
    assert got(ask(world, offset=end)).parts == ""
    for outside in (-1, end + 1):
        assert isinstance(ask(world, offset=outside), Refusal), outside
        assert refused(ask(world, offset=outside)) != "no_such"


def test_an_artifact_that_is_not_there_is_no_such(world: World) -> None:
    world.make(text(1, "Lunch at one."))
    for never in ("a-0000000000ff", "not an id", ""):
        assert refused(ask(world, never)) == "no_such", never
    run(world.store.delete(ARTIFACT, YOU, "you"))
    assert refused(ask(world)) == "no_such"
    assert refused(ask(world, version=1)) == "no_such"


class _Locked(SqliteArtifactLibrary):
    """A library whose file is locked as the parts are read."""

    async def get(self, artifact_id: str) -> ArtifactAt | None | Failure:
        return STORE_FAILURE


def test_a_failure_of_the_store_is_given(world: World) -> None:
    world.make(text(1, "Lunch at one."))
    assert ask(world, library=_Locked(world.connection)) == STORE_FAILURE


def test_the_service_runs_the_wire_of_the_read() -> None:
    assert wire_artifacts in WIRES

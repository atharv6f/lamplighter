"""Tests of the reader of artifacts, which the gate looks through."""

import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from lamplighter.adapters.sqlite import SqliteArtifactLibrary
from lamplighter.app.readers import ArtifactReader
from lamplighter.core import Deleted, Thing
from lamplighter.ports import (
    LAST,
    AddPart,
    ArtifactPart,
    Asker,
    Failure,
    TakeOutPart,
    ThingName,
    WriteCells,
)
from tests.artifact_kit import (
    ARTIFACT,
    RUN,
    YOU,
    World,
    change,
    eating_list,
    open_world,
    part_id,
    text,
)
from tests.port_counter import STORE_FAILURE
from tests.sqlite.helpers import run
from tests.things_kit import things_with

ROW, PLACE = part_id(10), part_id(2)


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    opened = open_world(tmp_path)
    opened.make(*eating_list(), text(5, "Notes"))
    yield opened
    opened.connection.close()


def look(
    world: World, part: str | None = None, at: int | None = None, asker: Asker = "you"
) -> Thing | Deleted | None | Failure:
    things = things_with({"artifact": ArtifactReader(world.library)})
    return run(things.look(ThingName("artifact", ARTIFACT, part, at), asker))


def test_an_artifact_is_named_by_its_title_and_its_version(world: World) -> None:
    world.saved(WriteCells(ROW, 1, {PLACE: "Cafe Zero"}))
    name = ThingName("artifact", ARTIFACT)
    assert look(world) == Thing(name, "Picnic plan", False, False, "2")
    never = ThingName("artifact", "a-0000000000ff")
    things = things_with({"artifact": ArtifactReader(world.library)})
    assert run(things.look(never, "you")) is None


def test_a_part_or_a_cell_must_be_there_at_that_version(world: World) -> None:
    world.saved(TakeOutPart(part_id(3), 1))
    for part, at in (
        (ROW, None),
        (ROW, 1),
        (f"{ROW}.{PLACE}", None),
        (f"{ROW}.{part_id(3)}", 1),
        (part_id(5), 2),
        (None, 2),
    ):
        assert isinstance(look(world, part, at), Thing), (part, at)
    for part, at in (
        (part_id(3), None),
        (f"{ROW}.{part_id(3)}", 2),
        (f"{PLACE}.{ROW}", None),
        (f"{ROW}.{part_id(5)}", None),
        (f"{part_id(5)}.{PLACE}", None),
        (f"{part_id(99)}.{PLACE}", None),
        (part_id(99), 1),
        (ROW, 3),
        (None, 3),
    ):
        assert look(world, part, at) is None, (part, at)


def test_a_cell_is_in_a_column_beside_its_row(world: World) -> None:
    other = part_id(6)
    world.saved(
        AddPart(other, "list", None, LAST),
        AddPart(part_id(7), "column", other, LAST),
    )
    assert isinstance(look(world, part_id(7)), Thing)
    assert look(world, f"{ROW}.{part_id(7)}") is None


def test_a_private_artifact_is_none_to_other_runs_also_when_deleted(
    world: World,
) -> None:
    name = ThingName("artifact", ARTIFACT)
    assert isinstance(look(world, asker="run"), Thing)
    mark = replace(change(), by=RUN, asker="private_run", outside=True)
    run(world.store.save(mark))
    assert look(world, asker="run") is None
    found = look(world, asker="private_run")
    assert found == Thing(name, "Picnic plan", True, True, "1")
    run(world.store.delete(ARTIFACT, YOU, "you"))
    assert look(world) == Deleted(name, private=True)
    assert look(world, asker="run") is None
    run(world.store.empty(ARTIFACT, YOU))
    assert look(world) == Deleted(name, private=True)
    assert look(world, asker="run") is None


class _Unreadable(SqliteArtifactLibrary):
    """A library whose file is locked just as one of the parts is read."""

    def __init__(self, connection: sqlite3.Connection, locked: str) -> None:
        super().__init__(connection)
        self.locked = locked

    async def part_at(
        self, artifact_id: str, version: int, part_id: str
    ) -> ArtifactPart | None | Failure:
        if part_id == self.locked:
            return STORE_FAILURE
        return await super().part_at(artifact_id, version, part_id)


def test_a_failure_of_the_store_is_given(world: World) -> None:
    for locked in (ROW, PLACE):
        world.library = _Unreadable(world.connection, locked)
        assert look(world, f"{ROW}.{PLACE}") == STORE_FAILURE
        assert look(world, locked) == STORE_FAILURE
    assert isinstance(look(world), Thing)

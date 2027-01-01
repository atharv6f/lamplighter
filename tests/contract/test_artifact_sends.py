"""The promises of ArtifactSends, against every store of the copies you sent out.

A copy is added by the act store, with the row that starts its session, and goes
when its deleted artifact is emptied.
"""

import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteArtifactSends,
    SqliteArtifactStore,
)
from lamplighter.ports import (
    ActChange,
    ActStore,
    ArtifactSend,
    ArtifactSends,
    BlobHandle,
    ByYou,
    Failure,
    HandedFile,
)
from tests.artifact_kit import ARTIFACT, new, text
from tests.fake_clock import FakeClock
from tests.sqlite.helpers import AT, opened, run

FILE = HandedFile("Picnic plan.docx", BlobHandle("ab" * 32, 9, "made-up/word"))
TO_DRIVE = ArtifactSend("k-1", ARTIFACT, 1, "google_drive", AT, "sess-1", FILE)
TO_NOTION = ArtifactSend(
    "k-2", ARTIFACT, 2, "notion", AT, "sess-2", tab="p-0000000000a1"
)


@dataclass
class World:
    """The act store that adds a copy, and the store that reads them."""

    acts: ActStore
    sends: ArtifactSends
    connection: sqlite3.Connection


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    connection = opened(tmp_path / "state.db")
    yield World(
        SqliteActStore(connection, FakeClock(), 2_000),
        SqliteArtifactSends(connection),
        connection,
    )
    connection.close()


def add(world: World, send: ArtifactSend) -> None:
    saved = run(world.acts.save(None, ActChange(send=send)))
    assert not isinstance(saved, Failure), saved


def test_an_artifact_s_copies_are_given_as_added_the_newest_first(world: World) -> None:
    assert run(world.sends.of(ARTIFACT)) == ()
    add(world, TO_DRIVE)
    add(world, TO_NOTION)
    add(world, replace(TO_DRIVE, send_id="k-3", artifact_id="a-another"))
    assert run(world.sends.of(ARTIFACT)) == (TO_NOTION, TO_DRIVE)


def test_one_copy_is_found_by_its_id(world: World) -> None:
    add(world, TO_DRIVE)
    assert run(world.sends.get("k-1")) == TO_DRIVE
    assert run(world.sends.get("k-9")) is None


def test_emptying_a_deleted_artifact_removes_its_copies(world: World) -> None:
    store = SqliteArtifactStore(world.connection, FakeClock(), 20_000)
    assert not isinstance(run(store.make(new(text(1, "Bread")))), Failure)
    add(world, TO_DRIVE)
    assert run(store.delete(ARTIFACT, ByYou("app"), "you")) is None
    assert run(world.sends.of(ARTIFACT)) == (TO_DRIVE,)
    assert run(store.empty(ARTIFACT, ByYou("app"))) is None
    assert run(world.sends.of(ARTIFACT)) == ()

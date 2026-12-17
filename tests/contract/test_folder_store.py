"""The promises of FolderStore, against every folder store.

Folders are made by the act store, with an act, so each test makes them
through it.
"""

import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from lamplighter.adapters import FileBlobStore
from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteEventLog,
    SqliteFolderStore,
)
from lamplighter.adapters.sqlite.retention import export_session
from lamplighter.core.event_types import READ_VERSION, SESSION_NAMED
from lamplighter.ports import (
    ActChange,
    ActStore,
    Failure,
    FolderRow,
    FolderStore,
    NewEvent,
    SessionDelete,
    SideLogEvents,
)
from lamplighter.ports.json_value import JsonValue
from tests.fake_clock import FakeClock
from tests.sqlite.helpers import AT, failure_of, opened, run

LATER = "2026-11-26T07:40:00.000Z"


@dataclass
class World:
    """The act store that makes folders, and the store that reads them."""

    acts: ActStore
    folders: FolderStore
    connection: sqlite3.Connection


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    connection = opened(tmp_path / "state.db")
    yield World(
        SqliteActStore(connection, FakeClock(), 2_000),
        SqliteFolderStore(connection),
        connection,
    )
    connection.close()


def folder(folder_id: str, name: str, at: str = AT) -> FolderRow:
    return FolderRow(folder_id=folder_id, name=name, created_at=at)


def test_folders_are_made_renamed_and_removed(world: World) -> None:
    trips = folder("fold-b", "Trips")
    plans = folder("fold-a", "Plans", LATER)
    run(world.acts.save(None, ActChange(folders=(plans, trips))))
    assert run(world.folders.all()) == (trips, plans)
    renamed = folder("fold-b", "Holidays", LATER)
    run(world.acts.save(None, ActChange(folders=(renamed,))))
    # A rename keeps the time the folder was made.
    assert run(world.folders.all()) == (folder("fold-b", "Holidays"), plans)
    run(world.acts.save(None, ActChange(remove_folders=("fold-b",))))
    assert run(world.folders.all()) == (plans,)


def test_a_folder_never_saved_cannot_be_removed(world: World) -> None:
    refused = run(world.acts.save(None, ActChange(remove_folders=("fold-z",))))
    assert failure_of(refused).kind == "invalid_input"


def test_no_folder_is_there_at_first(world: World) -> None:
    assert run(world.folders.all()) == ()


def _named(world: World, session: str, **payload: JsonValue) -> None:
    event = NewEvent(
        SESSION_NAMED,
        READ_VERSION[SESSION_NAMED],
        {"session": session, **payload},
        AT,
    )
    saved = run(
        world.acts.save(None, ActChange(side_logs=(SideLogEvents(session, (event,)),)))
    )
    assert not isinstance(saved, Failure), saved


def test_filed_gives_each_session_s_newest_folder(world: World) -> None:
    _named(world, "sess-a", folder="fold-1")
    _named(world, "sess-b", folder="fold-1")
    _named(world, "sess-a", folder="fold-2")
    # A name alone leaves the folder as it was.
    _named(world, "sess-a", name="Trip plans")
    assert run(world.folders.filed()) == {"sess-a": "fold-2", "sess-b": "fold-1"}


def test_a_session_taken_out_of_its_folder_is_not_filed(world: World) -> None:
    _named(world, "sess-a", folder="fold-1")
    _named(world, "sess-a", folder=None)
    _named(world, "sess-c", name="Never filed")
    assert run(world.folders.filed()) == {}


def test_a_deleted_session_is_not_filed(world: World, tmp_path: Path) -> None:
    clock = FakeClock()
    log = SqliteEventLog(world.connection, {}, 2_000)
    run(log.append("sess-a", [NewEvent("note", 1, {"text": "made up"}, AT)], 0))
    _named(world, "sess-a", folder="fold-1")
    blobs = FileBlobStore(tmp_path / "blobs", clock, 2_000)
    report = run(
        export_session(world.connection, blobs, "sess-a", tmp_path / "out", clock)
    )
    assert not isinstance(report, Failure), report
    delete = ActChange(delete=SessionDelete("sess-a", report.files_sha256))
    assert not isinstance(run(world.acts.save(None, delete)), Failure)
    assert run(world.folders.filed()) == {}

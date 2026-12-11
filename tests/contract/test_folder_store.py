"""The promises of FolderStore, against every folder store.

Folders are made by the act store, with an act, so each test makes them
through it.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from lamplighter.adapters.sqlite import SqliteActStore, SqliteFolderStore
from lamplighter.ports import ActChange, ActStore, FolderRow, FolderStore
from tests.fake_clock import FakeClock
from tests.sqlite.helpers import AT, failure_of, opened, run

LATER = "2026-11-26T07:40:00.000Z"


@dataclass
class World:
    """The act store that makes folders, and the store that reads them."""

    acts: ActStore
    folders: FolderStore


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    connection = opened(tmp_path / "state.db")
    yield World(
        SqliteActStore(connection, FakeClock(), 2_000), SqliteFolderStore(connection)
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

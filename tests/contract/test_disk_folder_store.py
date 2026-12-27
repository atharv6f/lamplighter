"""The promises of DiskFolderStore, against every store of the folders you opened.

A folder is opened and closed by the act store, with an act, so each test does
it through one.
"""

import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from lamplighter.adapters.sqlite import SqliteActStore, SqliteDiskFolderStore
from lamplighter.ports import (
    ActChange,
    ActStore,
    DiskFolder,
    DiskFolderStore,
    Failure,
)
from tests.fake_clock import FakeClock
from tests.sqlite.helpers import AT, opened, run

LATER = "2026-11-26T07:40:00.000Z"
PHOTOS = DiskFolder("/Users/nina/Photos", "change", AT)
TAXES = DiskFolder("/Users/nina/Documents/Taxes", "read", AT)


@dataclass
class World:
    """The act store that opens folders, and the store that reads them."""

    acts: ActStore
    folders: DiskFolderStore
    connection: sqlite3.Connection


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    connection = opened(tmp_path / "state.db")
    yield World(
        SqliteActStore(connection, FakeClock(), 2_000),
        SqliteDiskFolderStore(connection),
        connection,
    )
    connection.close()


def act(world: World, change: ActChange) -> None:
    assert not isinstance(run(world.acts.save(None, change)), Failure)


def test_no_folder_is_open_at_first(world: World) -> None:
    assert run(world.folders.all()) == ()


def test_folders_are_opened_and_closed(world: World) -> None:
    act(world, ActChange(open_on_disk=(PHOTOS, TAXES)))
    assert run(world.folders.all()) == (TAXES, PHOTOS)
    act(world, ActChange(close_on_disk=(TAXES.path,)))
    assert run(world.folders.all()) == (PHOTOS,)
    # Closed already, so it is as asked.
    act(world, ActChange(close_on_disk=(TAXES.path,)))
    assert run(world.folders.all()) == (PHOTOS,)


def test_the_newest_yes_says_what_may_be_done_there(world: World) -> None:
    act(world, ActChange(open_on_disk=(PHOTOS,)))
    only_read = replace(PHOTOS, access="read", opened_at=LATER)
    act(world, ActChange(open_on_disk=(only_read,)))
    assert run(world.folders.all()) == (only_read,)

"""The promises of PutOffStore, against every store of what you put off.

Rows are saved by the act store, with an act, so each test saves them
through it.
"""

import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from lamplighter.adapters.sqlite import SqliteActStore, SqlitePutOffStore
from lamplighter.ports import ActChange, ActStore, Failure, PutOffRow, PutOffStore
from tests.fake_clock import FakeClock
from tests.sqlite.helpers import AT, opened, run

NOW = "2026-11-26T07:40:00.000Z"
SOON = "2026-11-26T09:00:00.000Z"
LATER = "2026-11-27T09:00:00.000Z"


@dataclass
class World:
    """The act store that puts things off, and the store that reads them."""

    acts: ActStore
    put_off: PutOffStore
    connection: sqlite3.Connection

    def save(self, *rows: PutOffRow, back: tuple[str, ...] = ()) -> None:
        """Save rows and bring ids back, as one act does."""
        change = ActChange(put_off=rows, bring_back=back)
        saved = run(self.acts.save(None, change))
        assert not isinstance(saved, Failure), saved


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    connection = opened(tmp_path / "state.db")
    yield World(
        SqliteActStore(connection, FakeClock(), 2_000),
        SqlitePutOffStore(connection),
        connection,
    )
    connection.close()


def put_off(entry: str, until: str, since: str = AT) -> PutOffRow:
    return PutOffRow(entry_id=entry, since=since, until=until)


def test_after_gives_what_is_still_put_off_by_id(world: World) -> None:
    world.save(put_off("question:b", LATER), put_off("question:a", SOON))
    assert run(world.put_off.after(NOW)) == (
        put_off("question:a", SOON),
        put_off("question:b", LATER),
    )
    # At its own time a thing is back, not a moment after it.
    assert run(world.put_off.after(SOON)) == (put_off("question:b", LATER),)
    assert run(world.put_off.after(LATER)) == ()


def test_putting_a_thing_off_again_moves_its_time(world: World) -> None:
    world.save(put_off("failed_run:r1", SOON))
    world.save(put_off("failed_run:r1", LATER, since=NOW))
    assert run(world.put_off.after(NOW)) == (
        put_off("failed_run:r1", LATER, since=NOW),
    )


def test_what_is_brought_back_is_put_off_no_more(world: World) -> None:
    world.save(put_off("question:a", LATER), put_off("question:b", LATER))
    world.save(back=("question:a", "question:never"))
    assert run(world.put_off.after(NOW)) == (put_off("question:b", LATER),)


def test_a_save_drops_the_rows_whose_time_has_come(world: World) -> None:
    past = "2020-01-01T09:00:00.000Z"
    world.save(put_off("question:a", past))
    world.save(put_off("question:b", LATER))
    assert world.connection.execute("SELECT entry_id FROM put_off").fetchall() == [
        ("question:b",)
    ]

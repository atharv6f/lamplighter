"""The promises of ChangeStore, against every store of changes.

A change is saved by the act store, with the act that makes it, so each test
saves through it.
"""

import dataclasses
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from lamplighter.adapters.redacting import RedactingActStore, Redaction
from lamplighter.adapters.sqlite import SqliteActStore, SqliteChangeStore
from lamplighter.ports import (
    ActChange,
    ActStore,
    ByLamplighter,
    ByRun,
    ByYou,
    ChangeStore,
    Secret,
    ThingChange,
    ThingName,
)
from tests.fake_clock import FakeClock
from tests.sqlite.helpers import AT, failure_of, opened, run

MADE_UP = Secret("vault", "made-up-secret-0000")
GARDEN = ThingName("folder", "fold-1")
TRIPS = ThingName("folder", "fold-2")
MADE = ThingChange(GARDEN, "made", AT, ByYou("mac"), None, {"name": "Garden"})
RENAMED = ThingChange(
    GARDEN,
    "changed",
    AT,
    ByRun("sess-a", "run-1"),
    {"name": "Garden"},
    {"name": "Beans"},
)
GONE = ThingChange(GARDEN, "deleted", AT, ByYou("terminal"), {"name": "Beans"}, None)
BACK = ThingChange(GARDEN, "brought_back", AT, ByYou("mac"), None, {"name": "Beans"})
EMPTIED = ThingChange(GARDEN, "emptied", AT, ByLamplighter(), None, None)


@dataclass
class World:
    """The act store that saves changes, and the store that reads them."""

    acts: ActStore
    changes: ChangeStore
    connection: sqlite3.Connection


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    connection = opened(tmp_path / "state.db")
    yield World(
        SqliteActStore(connection, FakeClock(), 2_000),
        SqliteChangeStore(connection),
        connection,
    )
    connection.close()


def test_each_change_of_a_thing_is_given_oldest_first(world: World) -> None:
    other = dataclasses.replace(MADE, thing=TRIPS)
    assert run(world.changes.of(GARDEN)) == ()
    for changes in ((MADE, other), (RENAMED,)):
        assert isinstance(run(world.acts.save(None, ActChange(changes=changes))), int)
    assert run(world.changes.of(GARDEN)) == (MADE, RENAMED)
    assert run(world.changes.of(TRIPS)) == (other,)


def test_a_deleted_thing_s_changes_keep_its_names_while_it_can_come_back(
    world: World,
) -> None:
    for change in (MADE, GONE, BACK):
        assert isinstance(run(world.acts.save(None, ActChange(changes=(change,)))), int)
    assert run(world.changes.of(GARDEN)) == (MADE, GONE, BACK)


def test_an_emptied_thing_s_changes_hold_no_name_it_had(world: World) -> None:
    other = dataclasses.replace(MADE, thing=TRIPS)
    for changes in ((MADE, other), (RENAMED,), (GONE,), (EMPTIED,)):
        assert isinstance(run(world.acts.save(None, ActChange(changes=changes))), int)
    assert run(world.changes.of(GARDEN)) == tuple(
        dataclasses.replace(each, before=None, after=None)
        for each in (MADE, RENAMED, GONE, EMPTIED)
    )
    assert run(world.changes.of(TRIPS)) == (other,)


def test_a_save_that_fails_leaves_no_change(world: World) -> None:
    failing = ActChange(changes=(GONE,), restore=(GARDEN,))
    assert failure_of(run(world.acts.save(None, failing))).kind == "conflict"
    assert run(world.changes.of(GARDEN)) == ()


def test_a_change_that_cannot_be_saved_is_refused(world: World) -> None:
    for change, kind in (
        (dataclasses.replace(MADE, at="today"), "invalid_input"),
        (dataclasses.replace(MADE, after={"name": "x" * 3_000}), "too_large"),
    ):
        refused = run(world.acts.save(None, ActChange(changes=(change,))))
        assert failure_of(refused).kind == kind
    assert run(world.changes.of(GARDEN)) == ()


def test_a_row_that_does_not_fit_is_told(world: World) -> None:
    assert isinstance(run(world.acts.save(None, ActChange(changes=(MADE,)))), int)
    world.connection.execute("UPDATE changes SET made_by = '{}'")
    assert failure_of(run(world.changes.of(GARDEN))).kind == "fatal"


def test_a_secret_in_use_is_scrubbed_from_what_changed(world: World) -> None:
    scrubbing = RedactingActStore(
        world.acts, Redaction((MADE_UP,), lambda _s, _n: None)
    )
    change = dataclasses.replace(
        RENAMED,
        before={"name": MADE_UP.reveal()},
        after={"name": f"was {MADE_UP.reveal()}"},
        by=ByYou(MADE_UP.reveal()),
    )
    assert isinstance(run(scrubbing.save(None, ActChange(changes=(change,)))), int)
    found = run(world.changes.of(GARDEN))
    assert MADE_UP.reveal() not in repr(found)
    assert isinstance(found, tuple) and len(found) == 1

"""Contract tests for MissedRunSearch: the times a job did not run, by its name.

The SQLite adapter is the only one. Rows are written through the job
ledger, as the ticker writes them.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from lamplighter.adapters.sqlite import SqliteJobLedger, SqliteMissedRunSearch
from lamplighter.ports import (
    Failure,
    FoundMissed,
    JobLedger,
    MissedRunSearch,
    OccurrenceState,
)
from tests.missed_times import (
    claimed,
    private_job,
    skipped,
    write_ended,
    write_tick,
)
from tests.sqlite.helpers import opened, run

EARLY = "2026-11-30T06:30:00.000Z"
LATE = "2026-11-30T07:30:00.000Z"
LATER = "2026-11-30T08:30:00.000Z"


@dataclass
class World:
    """The job ledger and the search on one file."""

    ledger: JobLedger
    search: MissedRunSearch

    def missed(self, *words: str, limit: int = 50) -> tuple[FoundMissed, ...]:
        found = run(self.search.missed(words, limit))
        assert not isinstance(found, Failure), found
        return found


@pytest.fixture
def world(tmp_path: Path) -> Iterator[World]:
    connection = opened(tmp_path / "state.db")
    yield World(SqliteJobLedger(connection), SqliteMissedRunSearch(connection))
    connection.close()


def test_a_new_ledger_has_no_missed_time(world: World) -> None:
    assert world.missed("morning") == ()


def test_a_skipped_time_is_found_with_its_key_due_time_and_reason(
    world: World,
) -> None:
    row = skipped("morning-notes", EARLY, "overlap")
    write_tick(world.ledger, row)
    assert world.missed("morning") == (
        FoundMissed(row.key, "morning-notes", EARLY, "overlap", private=False),
    )


def test_a_refused_time_is_found_with_its_reason(world: World) -> None:
    key = write_ended(world.ledger, "inbox-sweep", EARLY, "refused", "daily_cap")
    [found] = world.missed("sweep")
    assert (found.key, found.reason) == (key, "daily_cap")


_RAN: tuple[OccurrenceState, ...] = ("ok", "failed", "expired", "delivery_failed")


@pytest.mark.parametrize("state", _RAN)
def test_a_time_that_ran_is_not_found(world: World, state: OccurrenceState) -> None:
    write_ended(world.ledger, "inbox-sweep", EARLY, state, None)
    assert world.missed("sweep") == ()


def test_a_time_still_running_is_not_found(world: World) -> None:
    write_tick(world.ledger, claimed("inbox-sweep", EARLY))
    assert world.missed("sweep") == ()


def test_a_name_holds_every_word_whatever_its_case(world: World) -> None:
    write_tick(world.ledger, skipped("Ünterlagen-Morning", EARLY))
    assert len(world.missed("morning", "ünterlagen")) == 1
    assert world.missed("morning", "evening") == ()


def test_hits_come_newest_due_first_up_to_the_limit(world: World) -> None:
    write_tick(
        world.ledger,
        skipped("notes-a", EARLY),
        skipped("notes-b", LATER),
        skipped("notes-c", LATE),
    )
    assert [found.job_id for found in world.missed("notes")] == [
        "notes-b",
        "notes-c",
        "notes-a",
    ]
    assert [found.job_id for found in world.missed("notes", limit=2)] == [
        "notes-b",
        "notes-c",
    ]


def test_a_private_job_s_time_is_private(world: World) -> None:
    write_tick(world.ledger, private_job(skipped("diary", EARLY)))
    [found] = world.missed("diary")
    assert found.private

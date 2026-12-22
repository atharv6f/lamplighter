"""A job's run and the job's run before it, from the run ledger and the log."""

import asyncio
import dataclasses
from typing import Any

from lamplighter.adapters.in_memory import InMemoryEventLog, InMemoryJobLedger
from lamplighter.core.job_run_before import job_facts, run_before
from lamplighter.core.second_look import EarlierRun, JobFacts
from lamplighter.ports import NOTHING_NEW, Event, Failure, OccurrenceRow
from tests.link.feeds import save_made
from tests.link.made_events import Log
from tests.test_second_look import ROW

LIMIT = 1_000_000


def row_at(day: int, **fields: Any) -> OccurrenceRow:
    """Give the job's row due on that day of the month, with its own session."""
    key = f"notes@2026-11-{day:02d}T07:30:00Z"
    session = f"{day:02d}" * 32
    made = dataclasses.replace(
        ROW,
        key=key,
        due_at=f"2026-11-{day:02d}T07:30:00.000Z",
        session_id=session,
    )
    return dataclasses.replace(made, **fields)


class ReadsCounted(InMemoryEventLog):
    """A log that keeps the session of each read."""

    def __init__(self) -> None:
        super().__init__({}, LIMIT)
        self.read_sessions: list[str] = []

    async def read(
        self, session_id: str, after_seq: int
    ) -> tuple[Event, ...] | Failure:
        self.read_sessions.append(session_id)
        return await super().read(session_id, after_seq)


class Bench:
    """A ledger of the job's rows, and a log of their sessions."""

    def __init__(self) -> None:
        self.ledger = InMemoryJobLedger()
        self.log = ReadsCounted()

    def holding(self, *rows: OccurrenceRow) -> None:
        assert asyncio.run(self.ledger.record_tick(rows, {}, ())) is None

    def ran(self, row: OccurrenceRow, trigger: str, config: str) -> None:
        assert row.session_id is not None
        log = Log(session=row.session_id)
        events = (
            log.started(),
            log.run(trigger=trigger, portable_config_id=config),
        )
        asyncio.run(save_made(self.log, *events))

    def before(self, row: OccurrenceRow) -> EarlierRun | None:
        found = asyncio.run(run_before(row, self.log, self.ledger))
        assert not isinstance(found, Failure), found
        return found


def test_the_newest_older_row_the_job_ran_in_is_the_one_before() -> None:
    bench = Bench()
    older, old, skipped, your_reply, now = (row_at(day) for day in (20, 21, 22, 23, 24))
    bench.holding(
        older,
        old,
        dataclasses.replace(
            skipped,
            state="skipped",
            reason="too_late",
            mode=None,
            session_id=None,
            ended_at=skipped.claimed_at,
        ),
        your_reply,
        now,
    )
    bench.ran(older, "job", "a" * 64)
    bench.ran(old, "repair", "b" * 64)
    # A message of yours in a job's session is no run of the job.
    bench.ran(your_reply, "message", "c" * 64)
    bench.ran(now, "job", "d" * 64)
    assert bench.before(now) == EarlierRun(
        job_hash=old.job_hash,
        check_hash=old.check_hash,
        wake_hash=old.wake_hash,
        config="b" * 64,
    )
    assert bench.before(older) is None


def test_the_walk_goes_past_a_page_of_rows_that_never_ran() -> None:
    bench = Bench()
    first = row_at(1, check_hash="9" * 64)
    quiet = [
        dataclasses.replace(
            row_at(2),
            key=f"notes@2026-11-02T07:{minute:02d}:00Z",
            due_at=f"2026-11-02T07:{minute:02d}:00.000Z",
        )
        for minute in range(55)
    ]
    now = row_at(3)
    bench.holding(first, *quiet, now)
    bench.ran(first, "job", "a" * 64)
    found = bench.before(now)
    assert found is not None and found.check_hash == "9" * 64


def test_only_a_run_the_job_started_in_its_own_session_has_job_facts() -> None:
    bench = Bench()
    old, now = row_at(20), row_at(21)
    bench.holding(old, now)
    bench.ran(old, "job", "a" * 64)
    assert now.session_id is not None

    def facts(session: str, trigger: str) -> JobFacts | None:
        found = asyncio.run(job_facts(session, trigger, bench.log, bench.ledger))
        assert not isinstance(found, Failure), found
        return found

    found = facts(now.session_id, "repair")
    assert found is not None and found.row == now
    assert found.earlier is not None and found.earlier.config == "a" * 64
    assert facts(now.session_id, "message") is None
    assert facts("e" * 64, "job") is None


def test_a_row_its_first_look_found_nothing_new_for_is_not_read() -> None:
    bench = Bench()
    old, quiet, now = row_at(20), row_at(21), row_at(22)
    bench.holding(old, quiet, now)
    moved = bench.ledger.move(quiet.key, "skipped", NOTHING_NEW, quiet.claimed_at)
    assert asyncio.run(moved) is None
    bench.ran(old, "job", "a" * 64)
    found = bench.before(now)
    assert found is not None and found.config == "a" * 64
    assert bench.log.read_sessions == [old.session_id]

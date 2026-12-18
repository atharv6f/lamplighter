"""Your presses on a job over the link: a run by hand, and a skip of one due time."""

import asyncio
import dataclasses
import hashlib
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.in_memory import InMemoryInbox
from lamplighter.adapters.sqlite import SqliteActStore, SqliteEventLog, SqliteJobLedger
from lamplighter.app.check_parts import CHECKS_FOLDER
from lamplighter.app.link import (
    ACTS,
    ActRunner,
    JobsParts,
    LinkContext,
    OwnParts,
    RunnerParts,
    SignalHub,
)
from lamplighter.app.link.job_acts import JOB_RUNNING, NO_SUCH_JOB, NOT_DUE, TIME_PASSED
from lamplighter.core import JobsReading
from lamplighter.core.link import LEVELS, Challenges
from lamplighter.core.occurrence_facts import facts_of
from lamplighter.ports import (
    Failure,
    JobSkip,
    OccurrenceRow,
    OccurrenceState,
    ScheduledJob,
    utc_text,
)
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import JobRunNowParams, JobSkipParams, Status
from tests.fake_clock import FakeClock
from tests.link.feeds import quiet_feed
from tests.link.no_operations import no_long_work
from tests.link.outbox_parts import outbox_parts
from tests.link.settings_kit import settings_parts
from tests.schedule_kit import disabled, job, jobs_file, utc
from tests.sqlite.helpers import opened

LIMIT = 200_000
NOTES = dataclasses.replace(job("notes", every_minutes=60), check="tidy-notes")
# The fake clock starts at 07:35:12.345 on this day: the next due time of
# the notes is 08:00, and the one it last passed is 07:00.
NEXT = "2026-11-26T08:00:00.000Z"
PASSED = "2026-11-26T07:00:00.000Z"
CHECK = b"#!/bin/sh\nexit 0\n"
CHECK_HASH = hashlib.sha256(CHECK).hexdigest()


@dataclasses.dataclass
class Bench:
    """A link whose acts save to a store on one file, with the jobs wired."""

    connection: sqlite3.Connection
    clock: FakeClock
    ledger: SqliteJobLedger
    acts: SqliteActStore
    runner: ActRunner
    jobs: list[ScheduledJob]

    def press(
        self, call: str, request_id: str = "req-1", **params: Any
    ) -> JsonObject | Refusal | Failure:
        record = ACT_PARAMS[call](request_id=request_id, **params)
        return asyncio.run(self.runner.run(call, record, "made-up client"))

    def answered(
        self, call: str, request_id: str = "req-1", **params: Any
    ) -> JsonObject:
        found = self.press(call, request_id, **params)
        assert isinstance(found, dict), found
        return found

    def refused(self, call: str, request_id: str = "req-1", **params: Any) -> Refusal:
        found = self.press(call, request_id, **params)
        assert isinstance(found, Refusal), found
        return found

    def unsettled(self) -> tuple[OccurrenceRow, ...]:
        found = asyncio.run(self.ledger.unsettled())
        assert not isinstance(found, Failure), found
        return found

    def scheduled(self, at: str, state: OccurrenceState) -> None:
        """Write the tick's row of the notes due at `at`, then move it to `state`."""
        instant = utc(at.removesuffix("Z").replace("T", " "))
        facts = facts_of(
            NOTES, jobs_file(*self.jobs), {"tidy-notes": CHECK_HASH}, instant
        )
        if state == "skipped":
            # The tick writes a skipped row as it is, never claimed first.
            row = facts.skipped(instant, "collapsed")
        else:
            row = facts.claimed(instant, "on_time")
        assert asyncio.run(self.ledger.record_tick((row,), {}, ())) is None
        if state not in ("running", "skipped"):
            moved = asyncio.run(self.ledger.move(row.key, state, None, at))
            assert moved is None, moved

    def horizon(self, at: str) -> None:
        assert asyncio.run(self.ledger.record_tick((), {"notes": at}, ())) is None


ACT_PARAMS: dict[str, Any] = {"job.run_now": JobRunNowParams, "job.skip": JobSkipParams}


async def _no_status() -> Status | Failure:
    raise AssertionError("no act here reads the status")


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Bench]:
    connection = opened(tmp_path / "state.db")
    clock = FakeClock()
    log = SqliteEventLog(connection, {}, LIMIT)
    ledger = SqliteJobLedger(connection)
    jobs = [NOTES]
    hub = SignalHub()
    checks = tmp_path / CHECKS_FOLDER
    checks.mkdir()
    (checks / "tidy-notes.sh").write_bytes(CHECK)
    parts = JobsParts(
        ledger, lambda: JobsReading(jobs_file(*jobs), None, None), tmp_path
    )
    context = LinkContext(
        log=log,
        status=_no_status,
        inbox=InMemoryInbox(LIMIT),
        feed=quiet_feed(log),
        signals=hub,
        ahead=lambda: {},
        **vars(outbox_parts(log, clock)),
        settings=settings_parts(),
        operations=no_long_work(hub),
        own=OwnParts([parts]),
    )
    acts = SqliteActStore(connection, clock, LIMIT)
    runner_parts = RunnerParts(
        acts=acts,
        challenges=Challenges(clock, CountingIds("ch")),
        clock=clock,
        safe=False,
        reading=lambda: False,
        saved=lambda: None,
        lock=asyncio.Lock(),
        ids=CountingIds("op"),
    )
    runner = ActRunner(context, runner_parts, ACTS, LEVELS)
    yield Bench(connection, clock, ledger, acts, runner, jobs)
    connection.close()


def test_a_run_by_hand_is_a_running_row_of_its_own_due_this_second(
    bench: Bench,
) -> None:
    answer = bench.answered("job.run_now", job="notes")
    (row,) = bench.unsettled()
    assert (row.job_id, row.state, row.mode) == ("notes", "running", "by_hand")
    assert row.due_at == "2026-11-26T07:35:12.000Z"
    assert row.key == "notes@2026-11-26T07:35:12Z#by_hand"
    # The check's hash is kept as a tick's claim keeps it.
    assert row.check_hash == CHECK_HASH
    occurrence = answer["occurrence"]
    assert isinstance(occurrence, dict)
    assert (occurrence["key"], occurrence["state"]) == (row.key, "running")
    assert occurrence["session"] == row.session_id


def test_a_run_by_hand_sent_twice_makes_one_row(bench: Bench) -> None:
    first = bench.answered("job.run_now", job="notes")
    bench.clock.wall = bench.clock.wall.replace(second=40)
    second = bench.answered("job.run_now", job="notes")
    assert first["occurrence"] == second["occurrence"]
    assert len(bench.unsettled()) == 1


def test_a_run_by_hand_waits_for_the_job_s_run_going_on(bench: Bench) -> None:
    bench.answered("job.run_now", job="notes")
    refused = bench.refused("job.run_now", "req-2", job="notes")
    assert (refused.reason, refused.message.text, refused.effect) == (
        "job_running",
        JOB_RUNNING,
        "none",
    )
    assert len(bench.unsettled()) == 1
    # Refused, the request is not remembered, so it may be sent again.
    assert asyncio.run(bench.acts.find("req-2")) is None


@pytest.mark.parametrize("state", ["running", "waiting"])
def test_a_run_by_hand_waits_for_a_scheduled_run_too(
    bench: Bench, state: OccurrenceState
) -> None:
    bench.scheduled(PASSED, state)
    assert bench.refused("job.run_now", job="notes").reason == "job_running"


def test_a_second_run_by_hand_in_the_same_second_takes_the_next(bench: Bench) -> None:
    bench.answered("job.run_now", job="notes")
    (first,) = bench.unsettled()
    moved = asyncio.run(bench.ledger.move(first.key, "ok", None, first.due_at))
    assert moved is None
    answer = bench.answered("job.run_now", "req-2", job="notes")
    occurrence = answer["occurrence"]
    assert isinstance(occurrence, dict)
    assert occurrence["key"] == "notes@2026-11-26T07:35:13Z#by_hand"


def test_a_run_by_hand_of_a_job_not_in_force_is_refused(bench: Bench) -> None:
    refused = bench.refused("job.run_now", job="water")
    assert (refused.reason, refused.message.text) == ("no_such", NO_SUCH_JOB)
    assert bench.unsettled() == ()


def test_a_skip_is_saved_for_the_tick_and_kept_once(bench: Bench) -> None:
    bench.answered("job.skip", job="notes", at=NEXT)
    bench.answered("job.skip", "req-2", job="notes", at=NEXT)
    assert asyncio.run(bench.ledger.skips()) == (JobSkip("notes", NEXT),)


def test_a_skip_takes_only_a_time_the_job_is_due(bench: Bench) -> None:
    for at in ("2026-11-26T08:30:00.000Z", "2026-11-26T08:00:00.001Z"):
        refused = bench.refused("job.skip", job="notes", at=at)
        assert (refused.reason, refused.message.text) == ("no_such", NOT_DUE)
    assert bench.refused("job.skip", job="notes", at="08:00").reason == "bad_request"
    assert bench.refused("job.skip", job="water", at=NEXT).message.text == NO_SUCH_JOB
    assert asyncio.run(bench.ledger.skips()) == ()


def test_a_paused_job_has_no_time_to_skip(bench: Bench) -> None:
    bench.jobs[0] = disabled(NOTES)
    assert bench.refused("job.skip", job="notes", at=NEXT).message.text == NOT_DUE


@pytest.mark.parametrize(
    ("state", "reason", "message"),
    [
        ("running", "job_running", JOB_RUNNING),
        ("waiting", "job_running", JOB_RUNNING),
        ("ok", "no_such", TIME_PASSED),
        ("skipped", "no_such", TIME_PASSED),
    ],
)
def test_a_time_the_tick_has_written_cannot_be_skipped(
    bench: Bench, state: OccurrenceState, reason: str, message: str
) -> None:
    bench.scheduled(PASSED, state)
    refused = bench.refused("job.skip", job="notes", at=PASSED)
    assert (refused.reason, refused.message.text) == (reason, message)


def test_a_time_behind_the_job_s_horizon_cannot_be_skipped(bench: Bench) -> None:
    bench.horizon(NEXT)
    assert bench.refused("job.skip", job="notes", at=NEXT).message.text == TIME_PASSED
    bench.horizon(utc_text(utc("2026-11-26 07:59:59")))
    bench.answered("job.skip", job="notes", at=NEXT)


def test_a_run_by_hand_at_a_due_time_does_not_stop_its_skip(bench: Bench) -> None:
    bench.clock.wall = utc("2026-11-26 08:00:00")
    bench.answered("job.run_now", job="notes")
    (row,) = bench.unsettled()
    moved = asyncio.run(bench.ledger.move(row.key, "ok", None, row.due_at))
    assert moved is None
    bench.answered("job.skip", "req-2", job="notes", at=NEXT)

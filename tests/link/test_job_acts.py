"""Your presses on a job over the link: a run by hand, and a skip of one due time."""

import asyncio
import dataclasses
import hashlib
from collections.abc import Iterator
from pathlib import Path

import pytest

from lamplighter.app.check_parts import CHECKS_FOLDER
from lamplighter.app.link.job_acts import JOB_RUNNING, NOT_DUE, TIME_PASSED
from lamplighter.app.link.saved_job import NO_SUCH_JOB
from lamplighter.core import job_of
from lamplighter.core.occurrence_facts import facts_of
from lamplighter.ports import (
    JobSkip,
    OccurrenceState,
    utc_text,
)
from scripts.made_up_jobs import set_jobs
from tests.link.job_act_bench import JobActBench, job_act_bench
from tests.schedule_kit import job, paused, utc
from tests.settings_text import with_local_first, with_paid_first

LIMIT = 200_000
NOTES = dataclasses.replace(job("notes", every_minutes=60), check="tidy-notes")
# The fake clock starts at 07:35:12.345 on this day: the next due time of
# the notes is 08:00, and the one it last passed is 07:00.
NEXT = "2026-11-26T08:00:00.000Z"
PASSED = "2026-11-26T07:00:00.000Z"
CHECK = b"#!/bin/sh\nexit 0\n"
CHECK_HASH = hashlib.sha256(CHECK).hexdigest()


@dataclasses.dataclass
class Bench(JobActBench):
    """The act bench, with the notes' rows the tick would write."""

    def scheduled(self, at: str, state: OccurrenceState) -> None:
        """Write the tick's row of the notes due at `at`, then move it to `state`."""
        instant = utc(at.removesuffix("Z").replace("T", " "))
        facts = facts_of(NOTES, {"tidy-notes": CHECK_HASH}, instant)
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


@pytest.fixture
def bench(tmp_path: Path) -> Iterator[Bench]:
    checks = tmp_path / CHECKS_FOLDER
    checks.mkdir()
    (checks / "tidy-notes.sh").write_bytes(CHECK)
    made = job_act_bench(tmp_path, [NOTES])
    yield Bench(**vars(made))
    made.connection.close()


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


@pytest.mark.parametrize(
    ("settings", "kept"), [(with_local_first(), True), (with_paid_first(), False)]
)
def test_a_run_by_hand_is_kept_here_when_it_starts_here(
    tmp_path: Path, settings: str, kept: bool
) -> None:
    made = job_act_bench(tmp_path, [job("tea")], settings=settings)
    made.answered("job.run_now", job="tea")
    (row,) = made.unsettled()
    assert job_of(row).kept_here is kept
    made.connection.close()


def test_a_run_by_hand_replies_on_the_mac_while_no_phone_is_paired(
    bench: Bench,
) -> None:
    bench.answered("job.run_now", job="notes")
    (row,) = bench.unsettled()
    assert job_of(row).channel == "telegram"
    assert row.deliver_to == "terminal"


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
    asyncio.run(set_jobs(bench.connection, [paused(NOTES)]))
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

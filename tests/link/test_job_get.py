"""One job over the link: its record, its next times, and what resuming would do."""

import asyncio
import dataclasses
import hashlib
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from lamplighter.adapters.in_memory import InMemoryRolloutLedger
from lamplighter.app.check_parts import CHECKS_FOLDER
from lamplighter.app.link.jobs import job_get
from lamplighter.core import JobsReading
from lamplighter.ports import Failure, JobSkip, OccurrenceRow, RolloutRow
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import JobGetParams, JobGetReturns
from tests.link.jobs_bench import NOTES, PAGE_WATCH, JobsBench, claimed
from tests.rollout_kit import override
from tests.schedule_kit import jobs_file

PAUSED_AT = "2026-11-25T09:00:00.000Z"
# The config each made-up run of the bench saves as the one it ran on.
RAN_ON = "a" * 64
OTHER = "b" * 64
SCRIPT = b"#!/bin/sh\nexit 0\n"
PAUSED = dataclasses.replace(NOTES, enabled=False, paused_at=PAUSED_AT)


class Bench(JobsBench):
    """The jobs bench, with one job's read."""

    def get(self, job: str = "notes") -> JobGetReturns:
        found = asyncio.run(job_get(self.context(), JobGetParams(job=job)))
        assert isinstance(found, JobGetReturns), found
        return found

    def refused(self, **params: Any) -> Refusal:
        found = asyncio.run(job_get(self.context(), JobGetParams(**params)))
        assert isinstance(found, Refusal), found
        return found

    def holding(self, *jobs: Any) -> None:
        self.reading = JobsReading(jobs_file(*jobs), None, None)

    def in_use(self, config: str) -> None:
        assert asyncio.run(self.rollout.append(override(config, None))) is None

    def horizon(self, at: str) -> None:
        assert asyncio.run(self.ledger.record_tick((), {"notes": at}, ())) is None


def texts(found: JobGetReturns) -> list[str]:
    assert found.if_resumed is not None
    return [line.text for line in found.if_resumed.changed]


def test_a_job_that_is_on_shows_its_next_few_times_and_no_resume() -> None:
    bench = Bench()
    bench.holding(NOTES, PAGE_WATCH)
    bench.ledger.skipped = (JobSkip("notes", "2026-11-26T09:00:00.000Z"),)
    found = bench.get()
    assert found.job.id == "notes" and found.job.enabled
    # The clock starts at 07:35:12: hourly from 08:00, five of them.
    assert [(due.at, due.skipped) for due in found.upcoming] == [
        ("2026-11-26T08:00:00.000Z", False),
        ("2026-11-26T09:00:00.000Z", True),
        ("2026-11-26T10:00:00.000Z", False),
        ("2026-11-26T11:00:00.000Z", False),
        ("2026-11-26T12:00:00.000Z", False),
    ]
    assert {due.job.job for due in found.upcoming} == {"notes"}
    assert found.if_resumed is None


def test_a_job_not_in_force_is_not_found() -> None:
    bench = Bench()
    bench.holding(NOTES)
    assert bench.refused(job="tea").reason == "no_such"


def test_a_paused_job_says_since_when_and_that_it_never_ran() -> None:
    bench = Bench()
    bench.holding(PAUSED)
    bench.in_use(RAN_ON)
    found = bench.get()
    assert found.upcoming == ()
    assert found.if_resumed is not None
    assert (found.if_resumed.paused_since, found.if_resumed.never_ran) == (
        PAUSED_AT,
        True,
    )
    assert (found.if_resumed.runs_at_once, found.if_resumed.changed) == (None, ())


def ran(bench: Bench, at: str, check_hash: str | None = None) -> OccurrenceRow:
    row = dataclasses.replace(claimed(NOTES, at), check_hash=check_hash)
    bench.write(row)
    bench.ran(row, "job", portable_config_id=RAN_ON)
    return row


def test_nothing_changed_since_the_last_run_says_nothing() -> None:
    bench = Bench()
    bench.holding(PAUSED)
    bench.in_use(RAN_ON)
    ran(bench, "2026-11-24 08:00")
    found = bench.get()
    assert found.if_resumed is not None and not found.if_resumed.never_ran
    assert texts(found) == []


def test_a_new_version_in_use_since_the_last_run_is_said() -> None:
    bench = Bench()
    bench.holding(PAUSED)
    bench.in_use(OTHER)
    ran(bench, "2026-11-24 08:00")
    assert texts(bench.get()) == [
        "The version in use changed since it last ran: its settings, rules,"
        " instructions or skills may differ."
    ]


def test_with_no_version_in_use_no_run_can_start() -> None:
    bench = Bench()
    bench.holding(PAUSED)
    assert texts(bench.get()) == ["No version is in use, so a run cannot start."]


def test_the_newest_run_is_the_measure_and_your_replies_are_not(
    tmp_path: Path,
) -> None:
    bench = Bench(folder=tmp_path)
    (tmp_path / CHECKS_FOLDER).mkdir()
    (tmp_path / CHECKS_FOLDER / "tidy.sh").write_bytes(SCRIPT)
    now = hashlib.sha256(SCRIPT).hexdigest()
    checked = dataclasses.replace(PAUSED, check="tidy")
    bench.holding(checked)
    bench.in_use(RAN_ON)
    ran(bench, "2026-11-23 08:00", check_hash="0" * 64)
    newest = ran(bench, "2026-11-24 08:00", check_hash=now)
    # Your reply in the newest job's session is a run, but not the job's.
    bench.ran(newest, "message")
    assert texts(bench.get()) == []
    (tmp_path / CHECKS_FOLDER / "tidy.sh").write_bytes(SCRIPT + b"# more\n")
    assert texts(bench.get()) == ["Its check tidy changed since it last ran."]
    (tmp_path / CHECKS_FOLDER / "tidy.sh").unlink()
    assert texts(bench.get()) == [
        "Its check tidy is not in the checks folder, so a run is refused."
    ]


def test_a_row_with_no_run_is_passed_over_for_the_one_before() -> None:
    bench = Bench()
    bench.holding(PAUSED)
    bench.in_use(OTHER)
    ran(bench, "2026-11-23 08:00")
    # A newer row whose session never started a run of the job.
    bench.write(claimed(NOTES, "2026-11-24 08:00"))
    found = bench.get()
    assert found.if_resumed is not None and not found.if_resumed.never_ran
    assert len(texts(found)) == 1


def test_a_missed_time_inside_its_catch_up_runs_at_once() -> None:
    bench = Bench()
    bench.holding(PAUSED)
    bench.in_use(RAN_ON)
    # The tick last looked at 06:30, and the clock is at 07:35: the 07:00
    # time would be caught up by the next tick.
    bench.horizon("2026-11-26T06:30:00.000Z")
    found = bench.get()
    assert found.if_resumed is not None
    assert found.if_resumed.runs_at_once == "2026-11-26T07:00:00.000Z"


def test_a_missed_time_you_skipped_or_past_the_tick_does_not_run() -> None:
    bench = Bench()
    bench.holding(PAUSED)
    bench.horizon("2026-11-26T07:35:00.000Z")
    found = bench.get()
    assert found.if_resumed is not None and found.if_resumed.runs_at_once is None
    other = Bench()
    other.holding(PAUSED)
    other.horizon("2026-11-26T06:30:00.000Z")
    other.ledger.skipped = (JobSkip("notes", "2026-11-26T07:00:00.000Z"),)
    found = other.get()
    assert found.if_resumed is not None and found.if_resumed.runs_at_once is None


def test_a_run_still_open_keeps_a_missed_time_from_running_at_once() -> None:
    bench = Bench()
    bench.holding(PAUSED)
    bench.horizon("2026-11-26T06:30:00.000Z")
    still = claimed(NOTES, "2026-11-26 06:00")
    bench.write(still)
    bench.ran(still, "job")
    found = bench.get()
    assert found.if_resumed is not None and found.if_resumed.runs_at_once is None


class Unreadable(InMemoryRolloutLedger):
    """A rollout ledger whose rows cannot be read."""

    async def rows(self) -> Sequence[RolloutRow] | Failure:
        return UNREADABLE


UNREADABLE = Failure(
    kind="unavailable", effect="none", message="Made-up failure.", source="rollout"
)


def test_a_failure_reading_the_rollout_is_given() -> None:
    bench = Bench(rollout=Unreadable())
    bench.holding(PAUSED)
    found = asyncio.run(job_get(bench.context(), JobGetParams(job="notes")))
    assert found == UNREADABLE

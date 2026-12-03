"""The daily report's Jobs section: counts by state, and the rows to look at."""

import asyncio
import dataclasses

from lamplighter.adapters.in_memory import InMemoryJobLedger, InMemoryMemoryStore
from lamplighter.app.report import day_lines
from lamplighter.core import jobs_lines
from lamplighter.ports import (
    Failure,
    OccurrenceRow,
    OccurrenceState,
    job_session_id,
)
from tests.projector_kit import ListedLog
from tests.test_job_runs import row_of

AT = "2026-11-26T23:59:00.000Z"


def at(instant: str, job_id: str = "morning-notes") -> OccurrenceRow:
    """A row of the job claimed for `instant`, given as YYYY-MM-DDTHH:MM."""
    key = f"{job_id}@{instant}:00Z"
    return dataclasses.replace(
        row_of(),
        key=key,
        job_id=job_id,
        due_at=f"{instant}:00.000Z",
        session_id=job_session_id(key),
    )


def ended(
    row: OccurrenceRow, state: OccurrenceState, reason: str | None = None
) -> OccurrenceRow:
    return dataclasses.replace(row, state=state, reason=reason, ended_at=AT)


def test_a_day_with_no_rows_has_no_section() -> None:
    assert jobs_lines([]) == []


def test_each_state_is_counted_and_each_row_to_look_at_has_a_line() -> None:
    rows = [
        ended(at("2026-11-26T06:00"), "ok"),
        ended(at("2026-11-26T07:00"), "ok"),
        ended(at("2026-11-26T08:00"), "failed", "limit:steps"),
        ended(at("2026-11-26T09:00"), "refused", "local_model_down"),
        ended(at("2026-11-26T10:00"), "expired"),
        ended(at("2026-11-26T11:00"), "delivery_failed", "blocked"),
        ended(at("2026-11-26T12:00"), "skipped", "overlap"),
        at("2026-11-26T13:00"),
    ]
    assert jobs_lines(rows) == [
        "Jobs:",
        "  delivery_failed: 1, expired: 1, failed: 1, ok: 2, refused: 1,"
        " running: 1, skipped: 1",
        "  morning-notes@2026-11-26T08:00:00Z failed: limit:steps",
        "  morning-notes@2026-11-26T09:00:00Z refused: local_model_down",
        "  morning-notes@2026-11-26T10:00:00Z expired",
        "  morning-notes@2026-11-26T11:00:00Z delivery_failed: blocked",
    ]


def report(ledger: InMemoryJobLedger) -> list[str] | Failure:
    return asyncio.run(
        day_lines(
            ListedLog([]), InMemoryMemoryStore(), ledger, "2026-11-26", None, None
        )
    )


def test_the_report_takes_the_rows_due_that_day_in_utc() -> None:
    ledger = InMemoryJobLedger()
    rows = (
        at("2026-11-25T23:59"),
        at("2026-11-26T00:00"),
        at("2026-11-26T23:59"),
        at("2026-11-27T00:00"),
    )
    assert asyncio.run(ledger.record_tick(rows, {}, ())) is None
    lines = report(ledger)
    assert not isinstance(lines, Failure)
    jobs = lines.index("Jobs:")
    assert lines[jobs : jobs + 3] == ["Jobs:", "  running: 2", "Memory: none"]
    # The log's part comes first, whole.
    assert lines[0] == "Day 2026-11-26, 00:00 to 24:00 UTC"


def test_a_ledger_that_cannot_be_read_fails_the_report() -> None:
    ledger = InMemoryJobLedger()
    failure = Failure("unavailable", "none", "The store is locked.", "made-up")
    ledger.fail_next = failure
    assert report(ledger) == failure

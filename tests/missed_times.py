"""Made-up job ledger rows for the times a job did not run, for search tests."""

import dataclasses
import json

from lamplighter.ports import (
    Failure,
    JobLedger,
    OccurrenceRow,
    OccurrenceState,
    job_session_id,
)
from tests.sqlite.helpers import AT, run


def _row(job_id: str, due_at: str, claimed: bool, reason: str | None) -> OccurrenceRow:
    key = f"{job_id}@{due_at.replace('.000Z', 'Z')}"
    job: dict[str, object] = {"id": job_id}
    return OccurrenceRow(
        key=key,
        job_id=job_id,
        due_at=due_at,
        state="running" if claimed else "skipped",
        reason=reason,
        mode="on_time" if claimed else None,
        session_id=job_session_id(key) if claimed else None,
        deliver_to="telegram",
        jobs_hash="a" * 64,
        job_hash="b" * 64,
        job_json=json.dumps(job),
        claimed_at=AT,
        ended_at=None if claimed else AT,
    )


def private_job(row: OccurrenceRow) -> OccurrenceRow:
    """The same row, of a job saved as private."""
    job = {**json.loads(row.job_json), "private": True}
    return dataclasses.replace(row, job_json=json.dumps(job))


def skipped(job_id: str, due_at: str, reason: str = "collapsed") -> OccurrenceRow:
    """A due time the tick skipped."""
    return _row(job_id, due_at, claimed=False, reason=reason)


def claimed(job_id: str, due_at: str) -> OccurrenceRow:
    """A due time the tick claimed, so its run starts."""
    return _row(job_id, due_at, claimed=True, reason=None)


def write_tick(ledger: JobLedger, *rows: OccurrenceRow) -> None:
    """Write skipped or claimed rows, as one tick does."""
    assert run(ledger.record_tick(list(rows), {}, ())) is None


def write_ended(
    ledger: JobLedger,
    job_id: str,
    due_at: str,
    state: OccurrenceState,
    reason: str | None,
) -> str:
    """Claim a due time, then move it to an end state; give its key."""
    row = claimed(job_id, due_at)
    assert run(ledger.record_tick([row], {}, ())) is None
    moved = run(ledger.move(row.key, state, reason, AT))
    assert not isinstance(moved, Failure), moved
    return row.key

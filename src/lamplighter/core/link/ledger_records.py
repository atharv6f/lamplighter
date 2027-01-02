"""The run ledger as the owner link gives it: one occurrence, and the mark. Pure."""

import hashlib
from collections.abc import Sequence

from lamplighter.core.job_runs import job_of
from lamplighter.ports import OccurrenceRow, canonical_json
from lamplighter.ports import owner_records as records


def occurrence_record(
    row: OccurrenceRow, last_run: records.Run | None, tries: int
) -> records.Occurrence:
    """Give one row of the run ledger as the link shows it.

    `last_run` is the newest run its job started in the occurrence's
    session, and `tries` how many it started there: 1, or more after repairs, and 0
    for a row that never ran. A row by hand counts as on time: only a
    catch-up after the job's time is late.
    """
    job = job_of(row)
    return records.Occurrence(
        key=row.key,
        job=records.JobName(job=row.job_id, kept_here=job.kept_here, rehearsal=False),
        due_at=row.due_at,
        state=row.state,
        reason=row.reason,
        late=row.mode == "catch_up",
        session=row.session_id,
        run=None if last_run is None else last_run.id,
        tries=tries,
        claimed_at=row.claimed_at,
        ended_at=row.ended_at,
    )


def job_runs_mark(
    rows: int, unsettled: Sequence[tuple[OccurrenceRow, records.Run | None]]
) -> str:
    """Give the mark of the run ledger: it moves when a row comes, ends or moves on.

    `rows` is how many rows the ledger holds, which grows with each new
    one, as no row is removed. A row still open is named with its state,
    what it waits for and its newest run, so a move between running and
    waiting, or a repair's new run, moves the mark. An ending row leaves the open ones,
    which moves it too, and an ended row never changes again.
    """
    still_open = [
        [row.key, row.state, row.reason, None if run is None else [run.id, run.state]]
        for row, run in unsettled
    ]
    shown = [rows, still_open]
    return hashlib.sha256(canonical_json(shown).encode("utf-8")).hexdigest()

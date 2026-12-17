"""Your presses on a job over the owner link: run it now, and skip one of its times.

Each saves one transaction with its request. Neither writes a scheduled
row of the run ledger: the tick stays the only writer of those, so a
key is written once. A run by hand is a row of its own form, which the
tick then starts as it starts every row, with the same checks.
"""

from collections.abc import Mapping
from datetime import datetime, timedelta

from lamplighter.app.check_hashes import check_hashes, file_bytes
from lamplighter.app.link.act_runner import ActRow, Plan, Saved
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.core import by_hand_row
from lamplighter.core.link import due_times, occurrence_record
from lamplighter.ports import (
    ActChange,
    Failure,
    JobNotRunning,
    JobsFile,
    JobSkip,
    OccurrenceRow,
    RowsQuery,
    ScheduledJob,
    is_time_text,
    utc_text,
)
from lamplighter.ports.owner_link import PAGE, Refusal, refusal
from lamplighter.ports.owner_records import (
    JobRunNowParams,
    JobRunNowReturns,
    JobSkipParams,
    JobSkipReturns,
)

NO_SUCH_JOB = "No job in force has that id."
JOB_RUNNING = "A run of this job is going on. Wait for it to end."
NOT_DUE = "That job is not due at that time."
TIME_PASSED = "That time has passed."
_ONE_MS = timedelta(milliseconds=1)


async def job_run_now(
    context: LinkContext, params: JobRunNowParams, client: str
) -> Plan | Refusal | Failure:
    """Plan a run of the job by hand: a `running` row of its own, due now.

    It is refused with `job_running` when a run of the job runs or waits,
    checked again inside the save. The tick starts it at its next pass,
    with every check a scheduled row gets.
    """
    parts = context.own.get(JobsParts)
    in_force = parts.reading().in_force
    job = _job_in(in_force, params.job)
    if in_force is None or job is None:
        return refusal("no_such", NO_SUCH_JOB)
    # TODO: refuse with `cap_reached` and `local_model_down` before the
    # save, by the chat's own check of a run that would end at once, once
    # that check is on the main branch. Until then the tick refuses a
    # private job's row when the model on this Mac is down, and the lane
    # ends a run at the cap.
    now = context.clock.now()
    taken = await _keys_from(parts, job.id, now)
    if isinstance(taken, Failure):
        return taken
    hashes = check_hashes(parts.folder, in_force, file_bytes)
    row = by_hand_row(job, in_force, hashes, now, taken)
    change = ActChange(ledger_row=row, holds=(JobNotRunning(job.id),))
    result = JobRunNowReturns(occurrence=occurrence_record(row, None, 0), at_pos=0)
    return Plan(
        Saved(change, result, clash=refusal("job_running", JOB_RUNNING)),
        state=row.key,
    )


async def _keys_from(
    parts: JobsParts, job_id: str, now: datetime
) -> set[str] | Failure:
    # The keys of the job's rows due from this second on. The tick claims
    # a row only once it is due, so these are rows by hand, the ones a new
    # row by hand could meet.
    start = utc_text(now.replace(microsecond=0))
    rows = await parts.ledger.page(RowsQuery(job_id=job_id, start=start, limit=PAGE))
    if isinstance(rows, Failure):
        return rows
    return {row.key for row in rows}


async def job_skip(
    context: LinkContext, params: JobSkipParams, client: str
) -> Plan | Refusal | Failure:
    """Plan the skip of one time a job is due, saved for the tick to write.

    The time must be one the job is due at that the tick has not reached:
    a time with a row is refused, with `job_running` while that row runs
    or waits. A time already skipped stays skipped.
    """
    if not is_time_text(params.at):
        return refusal("bad_request", "at: not a time in the saved form.")
    parts = context.own.get(JobsParts)
    in_force = parts.reading().in_force
    job = _job_in(in_force, params.job)
    if in_force is None or job is None:
        return refusal("no_such", NO_SUCH_JOB)
    if not _is_due(in_force, job.id, params.at):
        return refusal("no_such", NOT_DUE)
    reached = await _reached(parts, job.id, params.at)
    if reached is not None:
        return reached
    change = ActChange(skips=(JobSkip(job_id=job.id, due_at=params.at),))
    return Plan(Saved(change, JobSkipReturns(at_pos=0)), state=params.at)


def _job_in(in_force: JobsFile | None, job_id: str) -> ScheduledJob | None:
    jobs = in_force.jobs if in_force is not None else ()
    return next((job for job in jobs if job.id == job_id), None)


def _is_due(in_force: JobsFile, job_id: str, at: str) -> bool:
    # The job's due times in the one millisecond that starts at `at`. A
    # paused job has none.
    start = datetime.fromisoformat(at)
    due = due_times(in_force, start, start + _ONE_MS, frozenset())
    return any(one.job.job == job_id and one.at == at for one in due)


async def _reached(parts: JobsParts, job_id: str, at: str) -> Refusal | Failure | None:
    # Why the tick has already reached the time, or None. A row due then
    # that is not by hand is the time's own; with none, the time is
    # passed once the job's horizon is at it or after it.
    end = utc_text(datetime.fromisoformat(at) + _ONE_MS)
    rows = await parts.ledger.page(
        RowsQuery(job_id=job_id, start=at, end=end, limit=PAGE)
    )
    if isinstance(rows, Failure):
        return rows
    scheduled = [row for row in rows if row.mode != "by_hand"]
    if scheduled:
        return _row_refusal(scheduled[0])
    horizons = await parts.ledger.horizons()
    if isinstance(horizons, Failure):
        return horizons
    horizon = horizons.get(job_id)
    if horizon is not None and horizon >= at:
        return refusal("no_such", TIME_PASSED)
    return None


def _row_refusal(row: OccurrenceRow) -> Refusal:
    if row.state in ("running", "waiting"):
        return refusal("job_running", JOB_RUNNING)
    return refusal("no_such", TIME_PASSED)


ACTS: Mapping[str, ActRow] = {
    "job.run_now": ActRow(handler=job_run_now),
    "job.skip": ActRow(handler=job_skip),
}

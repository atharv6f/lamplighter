"""A job's run and the job's run before it, read from the run ledger and the log."""

from lamplighter.core.second_look import EarlierRun, JobFacts
from lamplighter.ports import (
    NOTHING_NEW,
    RUN_STARTED,
    EventLog,
    Failure,
    JobLedger,
    OccurrenceRow,
    RowsQuery,
)

# The triggers of the runs a job starts itself: its brief, and a repair.
JOB_TRIGGERS = ("job", "repair")
# Rows read at a time, walking back from a run's own row.
_PAGE = 50


async def job_facts(
    session_id: str, trigger: str, log: EventLog, jobs: JobLedger
) -> JobFacts | None | Failure:
    """Give the ledger row of a job's run and the job's run before it.

    None for a run that is no job's: one in no job's session, or one you
    started there with a message.
    """
    if trigger not in JOB_TRIGGERS:
        return None
    row = await jobs.of_session(session_id)
    if row is None or isinstance(row, Failure):
        return row
    earlier = await run_before(row, log, jobs)
    if isinstance(earlier, Failure):
        return earlier
    return JobFacts(row=row, earlier=earlier)


async def run_before(
    row: OccurrenceRow, log: EventLog, jobs: JobLedger
) -> EarlierRun | None | Failure:
    """Give the newest run of the row's job from an older row, or None with none.

    A row counts when its session holds a run the job started: a row
    skipped, or one whose first look found nothing new, holds none.
    """
    older_than = (row.due_at, row.key)
    while True:
        page = await jobs.page(
            RowsQuery(job_id=row.job_id, older_than=older_than, limit=_PAGE)
        )
        if isinstance(page, Failure):
            return page
        for older in page:
            found = await _ran(older, log)
            if found is not None:
                return found
        if len(page) < _PAGE:
            return None
        older_than = (page[-1].due_at, page[-1].key)


async def _ran(row: OccurrenceRow, log: EventLog) -> EarlierRun | None | Failure:
    # The row's run, from the newest run its job started in its session.
    # A row its first look found nothing new for holds no run, so its log
    # is not read: a job that wakes on a change can have many of those.
    if row.session_id is None or row.reason == NOTHING_NEW:
        return None
    events = await log.read(row.session_id, 0)
    if isinstance(events, Failure):
        return events
    starts = [
        event.payload
        for event in events
        if event.type == RUN_STARTED and event.payload.get("trigger") in JOB_TRIGGERS
    ]
    if not starts:
        return None
    config = starts[-1].get("portable_config_id")
    return EarlierRun(
        job_hash=row.job_hash,
        check_hash=row.check_hash,
        wake_hash=row.wake_hash,
        config=config if isinstance(config, str) else None,
    )

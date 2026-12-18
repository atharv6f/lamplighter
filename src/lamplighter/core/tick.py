"""One round of the scheduler: which occurrences are due, and what row each gets.

`tick` is pure and reads no clock. Its rule that a job's horizon never goes
down is what keeps a wall clock that steps back from making a key twice.
"""

from collections.abc import Mapping, Set
from dataclasses import dataclass
from datetime import datetime, timedelta

from lamplighter.core.schedule import occurrence_key, occurrences
from lamplighter.ports import (
    CHECKED_ROW_VERSION,
    CLAIMS,
    MISSING_CHECK,
    JobsFile,
    OccurrenceMode,
    OccurrenceRow,
    ScheduledJob,
    job_hash,
    job_json,
    job_session_id,
    utc_text,
)

# After a wake the service starts no job for this long. A wake may be one
# of macOS's dark wakes, a few seconds with the network still down, or a
# lid just opened before Wi-Fi joins, and a job run then fails on its
# first model call.
WAKE_SETTLE = timedelta(minutes=1)
# A run that starts within this of its time is on time, however late its
# tick came, so a job that never catches up still runs just after a wake:
# one due up to two minutes before the wake, which waits out the settle
# and the tick that saw the wake.
ON_TIME = timedelta(minutes=2) + WAKE_SETTLE + timedelta(seconds=15)


@dataclass(frozen=True, slots=True)
class TickPlan:
    """What one tick writes: its rows, each job's new horizon, and the horizons to drop.

    The rows are in the order of their `due_at`, then their job id.
    """

    rows: tuple[OccurrenceRow, ...]
    horizons: Mapping[str, str]
    removed: tuple[str, ...]


def catch_up_ends(due_at: str, catch_up_hours: int) -> str:
    """Give when an occurrence due at `due_at` may no longer start, as a saved time.

    It is the later of the job's hours to catch up and the margin an
    occurrence on time is given, so a job that never catches up still has
    the minutes it would start in.
    """
    window = max(ON_TIME, timedelta(hours=catch_up_hours))
    return utc_text(datetime.fromisoformat(due_at) + window)


def tick(
    jobs: JobsFile | None,
    horizons: Mapping[str, str],
    newest_due: Mapping[str, str],
    now: datetime,
    open_jobs: Set[str],
    check_hashes: Mapping[str, str | None],
) -> TickPlan:
    """Give the plan of one tick at `now`, from the jobs in force and the ledger.

    `jobs` is None when no version of the jobs file has ever been valid.
    `horizons` and `newest_due` are the ledger's, and `open_jobs` the ids of
    the jobs with a run that has not ended. `check_hashes` holds the hash
    of the file of each check and wake test a job in force names, or None
    for a file that is not there, and each claimed row keeps the hashes of
    its own job's. A job seen for the first time, or again after it left
    the file, starts at the later of `now` and its newest row, and gets no
    rows on that tick.
    """
    at = utc_text(now)
    upto = datetime.fromisoformat(at)
    in_file = jobs.jobs if jobs is not None else ()
    rows: list[OccurrenceRow] = []
    moved: dict[str, str] = {}
    for job in in_file:
        horizon = horizons.get(job.id)
        if horizon is None:
            moved[job.id] = max(at, newest_due.get(job.id, at))
            continue
        moved[job.id] = max(horizon, at)
        if job.enabled and jobs is not None:
            after = datetime.fromisoformat(horizon)
            due = occurrences(job, jobs.zone, after, upto)
            facts = _facts_of(job, jobs, check_hashes, upto)
            rows.extend(_rows_of(job, facts, due, upto, job.id in open_jobs))
    listed = {job.id for job in in_file}
    removed = tuple(sorted(job_id for job_id in horizons if job_id not in listed))
    rows.sort(key=lambda row: (row.due_at, row.job_id))
    return TickPlan(rows=tuple(rows), horizons=moved, removed=removed)


def _facts_of(
    job: ScheduledJob,
    jobs: JobsFile,
    check_hashes: Mapping[str, str | None],
    now: datetime,
) -> "_Facts":
    text = job_json(job, jobs.zone)
    check = None if job.check == CLAIMS else _hash_of(job.check, check_hashes)
    wake = None if job.wake_test is None else _hash_of(job.wake_test, check_hashes)
    return _Facts(job, jobs.hash, text, job_hash(text), utc_text(now), check, wake)


def _hash_of(name: str, check_hashes: Mapping[str, str | None]) -> str:
    # The caller reads every name a job in force gives, so a name that is
    # not in the map is a bug.
    found = check_hashes[name]
    return MISSING_CHECK if found is None else found


def _rows_of(
    job: ScheduledJob,
    facts: "_Facts",
    due: tuple[datetime, ...],
    now: datetime,
    run_open: bool,
) -> list[OccurrenceRow]:
    if not due:
        return []
    *older, newest = due
    rows = [facts.skipped(instant, "collapsed") for instant in older]
    late = now - newest
    if run_open:
        rows.append(facts.skipped(newest, "overlap"))
    elif late <= ON_TIME:
        rows.append(facts.claimed(newest, "on_time"))
    elif late > timedelta(hours=job.catch_up_hours):
        rows.append(facts.skipped(newest, "too_late"))
    else:
        rows.append(facts.claimed(newest, "catch_up"))
    return rows


@dataclass(frozen=True, slots=True)
class _Facts:
    # What every row of one job in one tick shares.
    job: ScheduledJob
    jobs_hash: str
    job_json: str
    job_hash: str
    now: str
    check_hash: str | None
    wake_hash: str | None

    def skipped(self, instant: datetime, reason: str) -> OccurrenceRow:
        return self._row(instant, reason=reason, claimed=None)

    def claimed(self, instant: datetime, mode: OccurrenceMode) -> OccurrenceRow:
        return self._row(instant, reason=None, claimed=mode)

    def _row(
        self, instant: datetime, reason: str | None, claimed: OccurrenceMode | None
    ) -> OccurrenceRow:
        key = occurrence_key(self.job.id, instant)
        return OccurrenceRow(
            key=key,
            job_id=self.job.id,
            due_at=utc_text(instant),
            state="skipped" if claimed is None else "running",
            reason=reason,
            mode=claimed,
            session_id=None if claimed is None else job_session_id(key),
            deliver_to=self.job.channel,
            jobs_hash=self.jobs_hash,
            job_hash=self.job_hash,
            job_json=self.job_json,
            claimed_at=self.now,
            ended_at=self.now if claimed is None else None,
            v=CHECKED_ROW_VERSION,
            # Only a claim runs the check, so only a claim keeps its hashes.
            check_hash=None if claimed is None else self.check_hash,
            wake_hash=None if claimed is None else self.wake_hash,
        )

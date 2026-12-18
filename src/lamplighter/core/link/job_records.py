"""A job in force as the owner link gives it, and the mark of the jobs. Pure.

The jobs file already holds every fact. These functions only put them in
the contract's records, so each read builds a job the same way.
"""

import dataclasses
import hashlib
from collections.abc import Sequence
from datetime import datetime

from lamplighter.core.link.marked_text import marked
from lamplighter.core.schedule import next_after
from lamplighter.ports import (
    WEEKDAYS,
    JobSkip,
    ScheduledJob,
    canonical_json,
    check_id_of_tests,
    job_hash,
    job_json,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import TEXT_CHARS
from lamplighter.ports.owner_wire import to_wire


def job_record(
    job: ScheduledJob, zone: str, wake_script: str | None, now: datetime
) -> records.Job:
    """Give a job in force as the link shows it, with its next due time after `now`.

    `zone` is the jobs file's. `wake_script` is the text of the job's wake
    test, which its first look runs, or None when it has none. A paused job
    is due never, so its `next_due` is None.
    """
    due = next_after(job, zone, now) if job.enabled else None
    return records.Job(
        id=job.id,
        job_hash=job_hash(job_json(job, zone)),
        # A brief set up after its chat read outside text holds that text.
        brief=marked(job.brief, "outside" if job.outside else "you"),
        times=job.times,
        # Every day is said by no list, as the contract asks.
        days=None if job.days in (None, WEEKDAYS) else job.days,
        every_minutes=job.every_minutes,
        once=job.once,
        zone=zone,
        reply_place="mac" if job.channel == "terminal" else "phone",
        private=job.private,
        read_outside=job.outside,
        catch_up_hours=job.catch_up_hours,
        wait_hours=job.wait_hours,
        limits=records.JobLimits(
            steps=job.max_steps, seconds=job.max_seconds, cost=job.max_micro_dollars
        ),
        enabled=job.enabled,
        # A coding job is judged by its repository's tests.
        check=job.check if job.code is None else check_id_of_tests(job.code),
        first_look=_first_look(job, wake_script),
        connector_tools=job.connector_tools,
        repo=job.code,
        base=job.base,
        mode=job.permission_mode,
        # Every run of a job is told to you.
        telling="always",
        next_due=None if due is None else utc_text(due),
    )


def _first_look(job: ScheduledJob, script: str | None) -> records.FirstLook | None:
    if job.wake_on_change is not None:
        return records.FirstLook(addresses=job.wake_on_change)
    if job.wake_test is None:
        return None
    # A wake test whose file is gone still names the look the job takes;
    # its run is refused until the file is back.
    text = None if script is None else _script_text(script)
    return records.FirstLook(script=text, addresses=())


def _script_text(script: str) -> records.MarkedText:
    # A file's lines are marked as from outside, whoever wrote them. A
    # script written by hand has no size limit, and a text past the link's
    # limit is cut, so one long script cannot make the answer too long to
    # send. The whole file stays in the checks folder.
    shown = marked(script[:TEXT_CHARS], "outside")
    return dataclasses.replace(shown, cut=len(script) > TEXT_CHARS)


def jobs_mark(
    jobs: Sequence[records.Job],
    problem: records.MarkedText | None,
    skips: Sequence[JobSkip],
) -> str:
    """Give the mark of the jobs: it moves whenever `job.list` would answer otherwise.

    It is worked out from the answer itself, so a change the file's bytes
    do not show, such as an edit of a first look's script or a due time
    passing, moves it too. The due times you skipped are in it, which the
    page of each job shows.
    """
    shown = [
        [to_wire(job) for job in jobs],
        None if problem is None else to_wire(problem),
        [[skip.job_id, skip.due_at] for skip in skips],
    ]
    return hashlib.sha256(canonical_json(shown).encode("utf-8")).hexdigest()

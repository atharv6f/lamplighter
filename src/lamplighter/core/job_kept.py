"""Whether a job is kept on this Mac, as a run is claimed or the job changed. Pure.

What a model on this Mac read and wrote for a job stays here. So the job is kept
once a run of it is to start on such a model, or once a chat that is kept
here gave it its words, until you say to send it out: you give it a model
elsewhere, or you say yes to words of a kept chat in a job that has one.
"""

import dataclasses
from datetime import datetime

from lamplighter.ports import (
    OccurrenceRow,
    ScheduledJob,
    job_from_json,
    job_hash,
    job_json,
    utc_text,
)


def row_kept_here(row: OccurrenceRow, starts_here: bool) -> OccurrenceRow:
    """Give a new row with its job kept, when its run is to start on this Mac.

    A row holds the job its run is built from, so the run stays here also when
    you choose another main model before it starts.
    """
    job = job_from_json(row.job_json)
    if job.private or not starts_here:
        return row
    text = job_json(dataclasses.replace(job, private=True))
    return dataclasses.replace(row, job_json=text, job_hash=job_hash(text))


def needs_your_yes(job: ScheduledJob, starts_here: bool) -> bool:
    """Say whether saving `job` would send what is kept here to a model elsewhere.

    A kept job goes on here while it has no model of its own, whatever your main
    model is now. Only a model you give it can take it elsewhere.
    """
    return job.private and job.model is not None and not starts_here


def sent_out(job: ScheduledJob, now: datetime) -> ScheduledJob:
    """Give the job with your yes, at `now`, to send out what it holds."""
    return dataclasses.replace(job, private=False, sent_out_at=utc_text(now))


def sends_out(before: ScheduledJob, after: ScheduledJob) -> bool:
    """Say whether saving `after` over `before` is a new yes to send words out."""
    return after.sent_out_at != before.sent_out_at


def may_know_run(
    job: ScheduledJob, private: bool, run_kept: bool, claimed_at: str
) -> bool:
    """Say whether a run of a job may know what an earlier run of the same job did.

    `private` says the new run is kept on this Mac, and `run_kept` that the
    earlier one was, which was claimed at `claimed_at`. Your yes to send the job
    out opens the runs claimed up to then to the job's own runs, and to no other.
    """
    return private or not run_kept or claimed_at <= (job.sent_out_at or "")

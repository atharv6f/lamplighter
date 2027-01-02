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
    if job.kept_here or not starts_here:
        return row
    text = job_json(dataclasses.replace(job, kept_here=True))
    return dataclasses.replace(row, job_json=text, job_hash=job_hash(text))


def needs_your_yes(job: ScheduledJob, starts_here: bool) -> bool:
    """Say whether saving `job` would send what is kept here to a model elsewhere.

    A kept job goes on here while it has no model of its own, whatever your main
    model is now. Only a model you give it can take it elsewhere.
    """
    return job.kept_here and job.model is not None and not starts_here


def sent_out(job: ScheduledJob, now: datetime) -> ScheduledJob:
    """Give the job with your yes, at `now`, to send out what it holds."""
    return dataclasses.replace(job, kept_here=False, sent_out_at=utc_text(now))


def sends_out(before: ScheduledJob, after: ScheduledJob) -> bool:
    """Say whether saving `after` over `before` is a new yes to send words out."""
    return after.sent_out_at != before.sent_out_at

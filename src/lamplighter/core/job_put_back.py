"""A job as it was before its last change. Pure.

What you told a job to be can be put back in one step. A pause, an end and what
Lamplighter marks by itself are no part of that: each has its own way back, and
putting the words back must not turn a paused job on.
"""

from collections.abc import Sequence
from datetime import datetime

from lamplighter.core.job_state import day_over
from lamplighter.ports import (
    ByLamplighter,
    JsonObject,
    ScheduledJob,
    ThingChange,
    job_fields,
    job_from_fields,
)

# What a change may have moved beside the setup, and is left as it is now. The first
# three say whether it goes on. The marks after them say what it holds: what it read
# since stays kept on this Mac, or stays sent out, whatever is put back. `private` is
# what an older change calls `kept_here`.
_NOT_SET_UP = frozenset(
    {
        "paused_at",
        "paused_until",
        "ended_at",
        "kept_here",
        "private",
        "outside",
        "sent_out_at",
        "kept_on",
        "without",
    }
)


def last_change(changes: Sequence[ThingChange], zone: str) -> ThingChange | None:
    """Give the newest change of how the job is set up, or None when it had none.

    `changes` are all of the job's, oldest first, and `zone` is where its days turn.
    """
    return next((each for each in reversed(changes) if what_changed(each, zone)), None)


def what_changed(change: ThingChange, zone: str) -> tuple[str, ...]:
    """Give the names of the parts of the setup that the change moved, sorted.

    None for one that made the job, deleted it or brought it back, nor for one that
    Lamplighter made by itself, such as keeping the first page a run made.
    """
    if isinstance(change.by, ByLamplighter):
        return ()
    if change.what != "changed" or change.before is None or change.after is None:
        return ()
    moved = (change.before.keys() | change.after.keys()) - _NOT_SET_UP
    if _last_day_had_passed(change.before, change.after, change.at, zone):
        moved -= {"until"}
    return tuple(sorted(moved))


def _last_day_had_passed(
    before: JsonObject, after: JsonObject, at: str, zone: str
) -> bool:
    # Turning a job back on takes away a last day that is over. That is how it goes
    # on, and not how you set it up: put back, the day would end the job again.
    was, now = before.get("until"), after.get("until")
    day = was.get("date") if isinstance(was, dict) else None
    if not isinstance(day, str) or (isinstance(now, dict) and now.get("date")):
        return False
    return day_over(day, zone) <= datetime.fromisoformat(at)


def as_it_was(job: ScheduledJob, change: ThingChange) -> ScheduledJob | str:
    """Give the job with what `change` moved put back, or why it can't be so."""
    fields, was = dict(job_fields(job)), change.before or {}
    for name in what_changed(change, job.zone):
        if name in was:
            fields[name] = was[name]
        else:
            fields.pop(name, None)
    return job_from_fields(fields)

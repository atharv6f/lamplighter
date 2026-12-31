"""A job as it was before its last change. Pure.

What you told a job to be can be put back in one step. A pause, an end and what
Lamplighter marks by itself are no part of that: each has its own way back, and
putting the words back must not turn a paused job on.
"""

from collections.abc import Sequence

from lamplighter.ports import (
    ScheduledJob,
    ThingChange,
    job_fields,
    job_from_fields,
)

# What a change may have moved beside the setup, and is left as it is now. The first
# three say whether it goes on. The marks after them say what it holds: what it read
# since stays kept on this Mac, or stays sent out, whatever is put back.
_NOT_SET_UP = frozenset(
    {
        "paused_at",
        "paused_until",
        "ended_at",
        "private",
        "outside",
        "sent_out_at",
        "kept_on",
        "without",
    }
)


def last_change(changes: Sequence[ThingChange]) -> ThingChange | None:
    """Give the newest change of how the job is set up, or None when it had none.

    `changes` are all of the job's, oldest first.
    """
    return next((each for each in reversed(changes) if what_changed(each)), None)


def what_changed(change: ThingChange) -> tuple[str, ...]:
    """Give the names of the parts of the setup that the change moved, sorted.

    None for one that made the job, deleted it or brought it back.
    """
    if change.what != "changed" or change.before is None or change.after is None:
        return ()
    return tuple(sorted((change.before.keys() | change.after.keys()) - _NOT_SET_UP))


def as_it_was(job: ScheduledJob, change: ThingChange) -> ScheduledJob | str:
    """Give the job with what `change` moved put back, or why it can't be so."""
    fields, was = dict(job_fields(job)), change.before or {}
    for name in what_changed(change):
        if name in was:
            fields[name] = was[name]
        else:
            fields.pop(name, None)
    return job_from_fields(fields)

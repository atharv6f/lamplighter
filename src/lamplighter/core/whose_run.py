"""Whose the next run of a job's session is: the job's, or yours."""

from collections.abc import Sequence

from lamplighter.core.put_aside import FOLLOW_UP
from lamplighter.core.run_view import view_of
from lamplighter.ports import JOBS_CHANNEL, Event, Failure, Inbound


def is_your_run(events: Sequence[Event], rows: Sequence[Inbound]) -> bool | Failure:
    """Say whether the run a job's session has open, or starts next, is yours.

    `events` are the session's own and `rows` its waiting rows, oldest
    first. An open run is yours when a message of yours started it: one you
    sent while the job worked joined the job's run, which stays the job's.
    With no run open, the oldest message that waits starts the next one. A
    stop or a press starts none, so it is passed over. With nothing to start
    a run, the session is the job's.
    """
    view = view_of(events)
    if isinstance(view, Failure):
        return view
    if view.run_id is not None:
        return view.trigger == "message"
    first = next((row for row in rows if row.kind == "message"), None)
    return first is not None and first.channel != JOBS_CHANNEL


def is_follow_up(events: Sequence[Event], rows: Sequence[Inbound]) -> bool | Failure:
    """Say whether the run a job's session has open, or starts next, is a follow-up.

    That is the run which puts to you what the job's own run put aside.
    `events` and `rows` are as for `is_your_run`.
    """
    view = view_of(events)
    if isinstance(view, Failure):
        return view
    if view.run_id is not None:
        return view.trigger == FOLLOW_UP
    first = next((row for row in rows if row.kind == "message"), None)
    return first is not None and first.follow_up is not None

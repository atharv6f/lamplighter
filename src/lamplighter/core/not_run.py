"""Tells you why your messages started no run, and uses up their rows."""

from collections.abc import Sequence

from lamplighter.core.routing import use_up_with_no_run
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_view import view_of
from lamplighter.ports import (
    JOBS_CHANNEL,
    Event,
    Failure,
    InboxEntry,
    Outbound,
    not_run_out_id,
)


async def tell_not_run(
    session_id: str,
    events: Sequence[Event],
    rows: Sequence[InboxEntry],
    why: str,
    deps: Deps,
) -> Failure | None:
    """Tell you `why` under each message in `rows`, then use the rows up.

    For a session with no run open, whose run cannot start until you do
    something, such as put a config in use. The rows are used up rather
    than kept, so the session is not tried again at every pass: you send
    the message again once it can start. The notices go first, each with
    an id from its message: a kill before the rows are used up puts the
    same notices again, which the outbox keeps once. A stop or a press
    gets none, as there is no run for it, a message you took back none,
    as you asked that it be left unread, and a job's brief none, as its
    job's own notice tells it. What a job's run put aside is no brief: its
    reply is out, and the job did run.
    """
    for row in rows:
        inbound = row.inbound
        if inbound.kind != "message" or row.taken_back:
            continue
        if inbound.channel == JOBS_CHANNEL and inbound.follow_up is None:
            continue
        notice = Outbound(
            out_id=not_run_out_id(session_id, inbound.channel, inbound.native_id),
            session_id=session_id,
            kind="notice",
            text=why,
        )
        queued = await deps.outbox.enqueue(notice)
        if queued is not None:
            return queued
    view = view_of(events)
    if isinstance(view, Failure):
        return view
    return await use_up_with_no_run(session_id, view, rows, not events, deps)

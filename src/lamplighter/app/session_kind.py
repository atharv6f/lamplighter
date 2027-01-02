"""Whether a session is a coding session, and whether it is kept on this Mac."""

from dataclasses import dataclass

from lamplighter.core import asked_workspace, kept_now
from lamplighter.ports import EventLog, Failure, Inbox


@dataclass(frozen=True)
class SessionKind:
    """What a chat that attaches to a session must know of it.

    `coding` says its first run, or the line that will start it, asks for
    a copy. `kept_here` says that it is kept on this Mac, or that its
    waiting line will make it so.
    """

    coding: bool
    kept_here: bool


async def session_kind(
    log: EventLog, inbox: Inbox, session_id: str
) -> SessionKind | Failure:
    """Read a session's kind from its events and its own lines not yet routed.

    The lines are read first: routing saves a run's first event before it
    takes the line out of the inbox, so a line gone by then is in the
    events read after, and none is missed.
    """
    pending = await inbox.pending()
    if isinstance(pending, Failure):
        return pending
    rows = [row for row in pending if row.inbound.conversation == session_id]
    events = await log.read(session_id, 0)
    if isinstance(events, Failure):
        return events
    kept_here = await kept_now(session_id, events, log)
    if isinstance(kept_here, Failure):
        return kept_here
    return SessionKind(
        coding=asked_workspace(events, rows) is not None,
        kept_here=kept_here or any(row.inbound.kept_here for row in rows),
    )

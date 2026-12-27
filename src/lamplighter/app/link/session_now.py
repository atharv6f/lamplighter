"""A session as the link shows it now: begun, or made from the message that waits."""

from dataclasses import dataclass

from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.folding import built_fold
from lamplighter.app.link.jobs_parts import JobsParts
from lamplighter.core import job_mode, saves_no_mode
from lamplighter.core.link import (
    SessionFold,
    is_waiting,
    now_of,
    session_as_sent,
    session_mode,
    waiting_session,
)
from lamplighter.ports import JOBS_CHANNEL, Failure, InboxEntry
from lamplighter.ports import owner_records as records


@dataclass(frozen=True)
class SessionNow:
    """A session's record as sent now, as of a place in the log.

    `mode` is the mode in force: for a session whose message still waits,
    the one the lane will save when it routes the message. `begun` says
    the session has events of its own: false while its first message waits.
    `choice` is what a run of it asked you and nothing has answered.
    """

    session: records.Session
    mode: records.PermissionMode
    begun: bool
    choice: records.ChoiceItem | None = None


async def session_now(
    context: LinkContext, session_id: str, head: int
) -> SessionNow | None | Failure:
    """Give the session as of `head`, or None when it neither began nor waits."""
    parts = context.feed.parts
    fold = await built_fold(parts.log, parts.outside, session_id, head + 1)
    if isinstance(fold, Failure):
        return fold
    if fold.session is not None:
        return await _as_sent(context, fold, fold.session, session_mode(fold))
    pending = await context.inbox.pending()
    if isinstance(pending, Failure):
        return pending
    for entry in filter(is_waiting, pending):
        if entry.inbound.conversation == session_id:
            mode = await starting_mode_shown(context, entry, head)
            if isinstance(mode, Failure):
                return mode
            mode = fold.changed_mode or mode
            made = waiting_session(entry.inbound, fold, mode)
            return await _as_sent(context, fold, made, mode)
    return None


async def starting_mode_shown(
    context: LinkContext, entry: InboxEntry, head: int
) -> records.PermissionMode | Failure:
    """Give the mode a waiting message's new session shows.

    It is the one the lane saves when it routes the message, as
    `starting_mode` gives it.
    """
    inbound = entry.inbound
    if saves_no_mode(inbound):
        return "auto"
    if inbound.channel == JOBS_CHANNEL:
        ledger = context.own.get(JobsParts).ledger
        return await job_mode(ledger, inbound.conversation)
    if inbound.sub_run is None:
        return context.default_mode()
    parts = context.feed.parts
    parent = await built_fold(
        parts.log, parts.outside, inbound.sub_run.session_id, head + 1
    )
    return parent if isinstance(parent, Failure) else session_mode(parent)


async def _as_sent(
    context: LinkContext,
    fold: SessionFold,
    session: records.Session,
    mode: records.PermissionMode,
) -> SessionNow | Failure:
    service = await context.feed.parts.service_now()
    if isinstance(service, Failure):
        return service
    shown = session_as_sent(session, now_of(service, (fold,)))
    return SessionNow(shown, mode, fold.session is not None, fold.choice)

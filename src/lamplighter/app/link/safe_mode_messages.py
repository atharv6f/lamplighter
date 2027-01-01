"""The capability `safe_mode_messages`: take a message back, and leave safe mode.

A message taken back keeps its inbox row, marked, because only the lanes
write a session's log: the next lane to read the session uses the row up
with no run. The act saves the mark and `message_taken_back` in the
session's side log in one transaction, which writes nothing unless the
row still waits and no run has saved the message.

Leaving safe mode takes back the messages you set aside, in the same way,
then empties the count of starts and ends the process, so that launchd
starts it again out of safe mode and its lanes run the rest.
"""

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from lamplighter.app.link.act_runner import ActRow, Plan, Saved
from lamplighter.app.link.context import LinkContext
from lamplighter.core.link import is_waiting, kept_entry
from lamplighter.core.link.taken_back import taken_back_event
from lamplighter.ports import (
    ActChange,
    Failure,
    InboxEntry,
    NoEventWithId,
    SideLogEvents,
    inbound_event_id,
    utc_text,
)
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    AttentionEntry,
    ServiceResumeParams,
    ServiceResumeReturns,
    SessionTakeBackParams,
    SessionTakeBackReturns,
)

_log = logging.getLogger(__name__)

_RUNNING = "The message's session is running now, so the message is no longer waiting."


@dataclass(frozen=True)
class SafeModeParts:
    """What taking a message back and leaving safe mode read and do.

    `running` says whether a pass of a session's run is going on now, as
    the run loop marks it. `safe` says this process runs in safe mode.
    `clear_starts` empties the count of starts, which is what put the
    service in safe mode. `end` ends the process with a status launchd
    starts it again after.
    """

    running: Callable[[str], bool]
    safe: bool
    clear_starts: Callable[[], Failure | None]
    end: Callable[[], None]


async def session_take_back(
    context: LinkContext, params: SessionTakeBackParams, client: str
) -> Plan | Refusal | Failure:
    """Plan the mark of one waiting message, and its `message_taken_back`.

    A run that is going on reads the messages before its next model call, and
    until then each can be taken back. Two can't, as the run acts on them before
    it saves them: one that asks for a copy of a repository, and one that
    stands in for another, which ends the run. A lane that routed the row
    between this read and the save, or a run that saved the message, makes
    the save refuse the same way.
    """
    del client
    waiting = await _waiting(context)
    if isinstance(waiting, Failure):
        return waiting
    row = next(
        (
            row
            for row in waiting
            if row.inbound.conversation == params.session
            and _item_of(row) == params.message
        ),
        None,
    )
    if row is None:
        return refusal("no_such", "No message of that session waits.")
    acted_on = row.inbound.workspace is not None or row.inbound.replaces is not None
    if acted_on and context.own.get(SafeModeParts).running(params.session):
        return refusal("already_running", _RUNNING)
    change = _taken_back(context, (row,))
    return Plan(
        Saved(
            change,
            SessionTakeBackReturns(at_pos=0),
            clash=refusal("already_running", _RUNNING),
        ),
        state="",
        session_id=params.session,
    )


async def after_take_back(
    context: LinkContext, params: SessionTakeBackParams, answer: JsonObject
) -> JsonObject:
    """Tell the watches that one message fewer waits."""
    del params
    context.signals.waiting_changed()
    return answer


async def service_resume(
    context: LinkContext, params: ServiceResumeParams, client: str
) -> Plan | Refusal | Failure:
    """Plan the marks of the messages you set aside, before safe mode ends.

    Every message that waits must be one you were shown, so none you have
    not seen runs. A message you set aside that no longer waits was taken
    back already, and is passed over.
    """
    del client
    if not context.own.get(SafeModeParts).safe:
        return refusal("not_in_safe_mode", "Lamplighter is not in safe mode.")
    if not set(params.set_aside) <= set(params.seen):
        return refusal(
            "bad_request", "Each message set aside must be one you were shown."
        )
    waiting = await _waiting(context)
    if isinstance(waiting, Failure):
        return waiting
    if any(_item_of(row) not in params.seen for row in waiting):
        return refusal(
            "changed_since_shown", "Another message came in since you were shown."
        )
    aside = tuple(row for row in waiting if _item_of(row) in params.set_aside)
    return Plan(
        Saved(
            _taken_back(context, aside),
            ServiceResumeReturns(at_pos=0),
            clash=refusal(
                "changed_since_shown", "A message changed since you were shown."
            ),
        ),
        state="",
    )


async def leave_safe_mode(
    context: LinkContext, params: ServiceResumeParams, answer: JsonObject
) -> JsonObject:
    """Empty the count of starts, then end the process, and give the answer.

    The marks are saved before this runs. When the count cannot be emptied
    the service stays in safe mode, and says why in its log: a repeat of
    the request tries again. The answer is sent before the process ends;
    if the end cuts it off, the client's repeat finds the request saved.
    """
    del params
    parts = context.own.get(SafeModeParts)
    if not parts.safe or "refusal" in answer:
        return answer
    cleared = parts.clear_starts()
    if cleared is not None:
        _log.error("Safe mode was not left: %s", cleared.message)
        return answer
    parts.end()
    return answer


async def resume_again(
    context: LinkContext, params: ServiceResumeParams, saved: JsonObject
) -> JsonObject | Failure:
    """Answer a repeat of a saved resume, and leave safe mode if it still holds.

    A kill after the marks were saved, before the process ended, leaves
    the service in safe mode at its next start. The repeat finishes then
    what the first call began.
    """
    pos = await context.log.head()
    if isinstance(pos, Failure):
        return pos
    return await leave_safe_mode(context, params, {**saved, "at_pos": pos})


async def kept_messages(
    context: LinkContext,
) -> tuple[AttentionEntry, ...] | Failure:
    """Give an entry for each message safe mode keeps, until it is taken back.

    Out of safe mode a lane takes each message soon, so none is kept, and
    a link with no parts of this capability, such as the reader's, keeps
    none either.
    """
    parts = context.own.find(SafeModeParts)
    if parts is None or not parts.safe:
        return ()
    waiting = await _waiting(context)
    if isinstance(waiting, Failure):
        return waiting
    return tuple(kept_entry(row.inbound) for row in waiting)


async def _waiting(context: LinkContext) -> list[InboxEntry] | Failure:
    pending = await context.inbox.pending()
    if isinstance(pending, Failure):
        return pending
    return [row for row in pending if is_waiting(row)]


def _item_of(row: InboxEntry) -> str:
    # A waiting message's item id is the event id its `user_message` will have.
    return inbound_event_id(row.inbound.channel, row.inbound.native_id)


def _taken_back(context: LinkContext, rows: Sequence[InboxEntry]) -> ActChange:
    # Each row marked, its `message_taken_back` in its session's side log,
    # and a hold that no run saved the message before the transaction.
    at = utc_text(context.clock.now())
    by_session: dict[str, list[InboxEntry]] = {}
    for row in rows:
        by_session.setdefault(row.inbound.conversation, []).append(row)
    return ActChange(
        side_logs=tuple(
            SideLogEvents(
                session,
                tuple(taken_back_event(session, row.inbound, at) for row in rows),
            )
            for session, rows in by_session.items()
        ),
        take_back=tuple(row.inbox_id for row in rows),
        holds=tuple(
            NoEventWithId(row.inbound.conversation, _item_of(row)) for row in rows
        ),
    )


ACTS: Mapping[str, ActRow] = {
    "session.take_back": ActRow(handler=session_take_back, after_save=after_take_back),
    "service.resume": ActRow(
        handler=service_resume,
        after_save=leave_safe_mode,
        on_repeat=resume_again,
    ),
}

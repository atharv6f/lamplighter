"""`session.send`: your message to a session, saved as its inbox row on `mac`."""

from lamplighter.app.link.act_runner import Plan, Saved, SavedRefusal
from lamplighter.app.link.chat_parts import ChatParts
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.folding import built_fold
from lamplighter.app.link.images import images_named
from lamplighter.app.link.mac_rows import MAC_CHANNEL, mac_message, unfit, why_it_ends
from lamplighter.app.link.modes import mode_event
from lamplighter.app.link.session_now import session_now
from lamplighter.core import looser
from lamplighter.core.event_types import SESSION_DELETED
from lamplighter.core.link import SessionFold
from lamplighter.ports import (
    ActChange,
    Failure,
    Inbound,
    SideLogEvents,
    inbound_event_id,
    service_session_id,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal, refusal

# The sessions you do not talk to: the service's own, which holds its
# notices, and a helper, which only its parent's run talks to.
_NOT_YOURS = {
    "service": "No run ever starts in the service's own session.",
    "helper": "A helper takes no messages. Send to the session that started it.",
}


async def session_send(
    context: LinkContext, params: records.SessionSendParams, client: str
) -> Plan | Refusal | Failure:
    """Plan the save of your message in a session, as an inbox row on `mac`.

    Expected refusals: `no_such` for a session that never was,
    `session_gone` for one deleted, `bad_request` for a session you do not
    talk to or a message the inbox would refuse, `no_such` for an image
    that is not here, `too_large` for one over
    the inbox's bound. At the cap, or in a private session with the model
    on this Mac down, the message is saved and the answer says so. In safe
    mode it is saved and kept, and nothing is refused for what holds now.

    A reply under a job's result starts a chat's run there. A job's session
    starts in the job's own mode, for a run nobody watches, so with it comes a
    move to your default mode when that one is tighter.
    """
    parts = context.own.get(ChatParts)
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    found = await session_now(context, params.session, head)
    if isinstance(found, Failure):
        return found
    if found is None:
        return await _no_session(context, params.session)
    session = found.session
    if session.session_kind in _NOT_YOURS:
        return refusal("bad_request", _NOT_YOURS[session.session_kind])
    images = await images_named(context, params.images)
    if isinstance(images, Refusal | Failure):
        return images
    now = utc_text(context.clock.now())
    row = mac_message(
        params.request_id,
        session.id,
        session.private,
        params.text,
        params.skill,
        now,
        images,
    )
    problem = unfit(row, parts.max_record_bytes)
    if problem is not None:
        return problem
    return await _saved(context, session, row, client, head)


async def _saved(
    context: LinkContext,
    session: records.Session,
    row: Inbound,
    client: str,
    head: int,
) -> Plan | Failure:
    # The save of a message the inbox takes, and what the answer says of it.
    service = await context.feed.parts.service_now()
    if isinstance(service, Failure):
        return service
    result = records.SessionSendReturns(
        message=inbound_event_id(MAC_CHANNEL, row.native_id),
        kept=service.safe,
        at_pos=0,
    )
    side_logs = await _asks_as_your_chats(
        context, session, client, row.received_at, head
    )
    if isinstance(side_logs, Failure):
        return side_logs
    change = ActChange(side_logs=side_logs, accept=(row,))

    async def starts_run() -> bool | Failure:
        return await _starts_run(context, session.id, head)

    why = (
        None
        if service.safe
        else await why_it_ends(context, session.private, session.model, starts_run)
    )
    if isinstance(why, Failure):
        return why
    way = Saved(change, result) if why is None else SavedRefusal(change, why)
    return Plan(way, state="", session_id=session.id)


async def after_send(
    context: LinkContext, params: object, answer: JsonObject
) -> JsonObject:
    """Wake the lanes for the saved row, and tell the watches a message waits.

    It runs after a message saved at the cap too: the row waits all the
    same, and the lane ends its run. `session.start` ends the same way.
    """
    del params
    context.own.get(ChatParts).wake_lanes()
    context.signals.waiting_changed()
    return answer


async def _no_session(context: LinkContext, session_id: str) -> Refusal | Failure:
    # A deleted session has its record in the service's own session, and
    # a message never brings its id back.
    events = await context.log.read(service_session_id(), 0)
    if isinstance(events, Failure):
        return events
    for event in events:
        if event.type == SESSION_DELETED and event.payload.get("session") == session_id:
            return refusal("session_gone", "That session was deleted.")
    return refusal("no_such", "No session has that id.")


async def _asks_as_your_chats(
    context: LinkContext, session: records.Session, client: str, at: str, head: int
) -> tuple[SideLogEvents, ...] | Failure:
    # A mode you set for the session yourself stays, and so does the mode of
    # a job at work, whose run the message joins.
    yours = context.default_mode()
    if session.session_kind != "job" or not looser(session.mode, yours):
        return ()
    parts = context.feed.parts
    fold = await built_fold(parts.log, parts.outside, session.id, head + 1)
    if isinstance(fold, Failure):
        return fold
    if fold.changed_mode is not None or _run_is_open(fold):
        return ()
    moved = mode_event(session.id, session.mode, yours, client, at)
    return (SideLogEvents(session.id, (moved,)),)


def _run_is_open(fold: SessionFold) -> bool:
    return fold.run is not None and fold.run.state != "ended"


async def _starts_run(
    context: LinkContext, session_id: str, head: int
) -> bool | Failure:
    # A message to a session with a run open joins that run.
    parts = context.feed.parts
    fold = await built_fold(parts.log, parts.outside, session_id, head + 1)
    if isinstance(fold, Failure):
        return fold
    return not _run_is_open(fold)

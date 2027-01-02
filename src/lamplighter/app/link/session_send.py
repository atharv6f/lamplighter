"""`session.send`: your message to a session, saved as its inbox row on `mac`."""

from dataclasses import replace

from lamplighter.app.kept_things import KeptThings
from lamplighter.app.link.act_runner import Plan, Saved, SavedRefusal
from lamplighter.app.link.attached import attached
from lamplighter.app.link.changed_message import send_changed
from lamplighter.app.link.chat_parts import ChatParts
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.folding import built_fold
from lamplighter.app.link.kept_here import reach_in
from lamplighter.app.link.linked import links_itself, newer_turns
from lamplighter.app.link.mac_rows import (
    MAC_CHANNEL,
    as_set,
    mac_message,
    no_model_chosen,
    unfit,
    why_it_ends,
)
from lamplighter.app.link.pressed_answer import why_not_pressed
from lamplighter.app.link.session_now import session_now
from lamplighter.core.live_path import live_path
from lamplighter.ports import (
    ActChange,
    Failure,
    Inbound,
    inbound_event_id,
    thing_name,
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
ONLY_AGAIN = "Only a message sent again can be answered in another way."


async def session_send(
    context: LinkContext, params: records.SessionSendParams, client: str
) -> Plan | Refusal | Failure:
    """Plan the save of your message in a session, as an inbox row on `mac`.

    Expected refusals: `no_such` for a session that never was,
    `session_gone` for one deleted, `bad_request` for a session you do not
    talk to or a message the inbox would refuse, `no_such` for an image
    or a file that is not here or a linked thing that is gone, `goes_out`
    for one kept on this Mac that needs your yes, `too_large` for one over
    the inbox's bound, `no_model` before a first model is chosen, in safe mode
    too. At the cap, or in a session kept on this Mac with the model there
    down, the message is saved and the answer says so. In safe mode it is
    saved and kept, and nothing is refused for what holds now.
    A pressed answer is refused as `not_open` once its question is closed.
    A message you changed is planned by `send_changed`, with its refusals.
    """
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
    if params.answers is not None or params.picked:
        refused = await why_not_pressed(context, params, session)
        if refused is not None:
            return refused
    if params.once is not None and params.replaces is None:
        return refusal("bad_request", ONLY_AGAIN)
    if params.replaces is not None:
        return await send_changed(context, params, session, params.replaces, client)
    return await _send_new(context, params, session, head)


async def _send_new(
    context: LinkContext,
    params: records.SessionSendParams,
    session: records.Session,
    head: int,
) -> Plan | Refusal | Failure:
    unanswerable = await no_model_chosen(context, session.model)
    if unanswerable is not None:
        return unanswerable
    events = await context.log.read(session.id, 0)
    if isinstance(events, Failure):
        return events
    reach = await reach_in(context, session.id, params.send_out)
    if isinstance(reach, Failure):
        return reach
    added = await attached(context, params.images, params.files, params.links, reach)
    if isinstance(added, Refusal | Failure):
        return added
    unlinkable = links_itself(added.links, session)
    if unlinkable is not None:
        return unlinkable
    newer = await newer_turns(context, live_path(events), reach.kept, added.links)
    if isinstance(newer, Failure):
        return newer
    now = utc_text(context.clock.now())
    row = mac_message(
        params.request_id,
        session.id,
        reach.kept,
        params.text,
        params.skill,
        now,
        as_set(session),
        added,
    )
    row = replace(row, answers=params.answers, picked=params.picked or (), newer=newer)
    problem = unfit(row, context.own.get(ChatParts).max_record_bytes)
    if problem is not None:
        return problem
    return await _saved(context, row, session, head)


async def _saved(
    context: LinkContext, row: Inbound, session: records.Session, head: int
) -> Plan | Failure:
    # The save of the row, with the reason when its run would end at once.
    service = await context.feed.parts.service_now()
    if isinstance(service, Failure):
        return service
    result = records.SessionSendReturns(
        message=inbound_event_id(MAC_CHANNEL, row.native_id),
        kept=service.safe,
        at_pos=0,
    )
    change = ActChange(accept=(row,))

    async def starts_run() -> bool | Failure:
        return await _starts_run(context, session.id, head)

    why = (
        None
        if service.safe
        else await why_it_ends(context, row.kept_here, session.model, starts_run)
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
    same, and the lane ends its run. Every act that starts a session ends
    the same way.
    """
    del params
    context.own.get(ChatParts).wake_lanes()
    context.signals.waiting_changed()
    return answer


async def after_session_send(
    context: LinkContext, params: records.SessionSendParams, answer: JsonObject
) -> JsonObject:
    """End as `after_send` does, once a changed message has cut the open run.

    The stop flag cuts a model call in flight at once, as `session.stop`
    does, so nothing more is spent on an answer that is replaced.
    """
    if params.replaces is not None:
        context.own.get(ChatParts).ask_stop(params.session)
    return await after_send(context, params, answer)


async def _no_session(context: LinkContext, session_id: str) -> Refusal | Failure:
    # Only you bring a deleted session back: a message to it never does.
    name = thing_name("chat", session_id)
    if name is None:
        return refusal("no_such", "No session has that id.")
    deleted = await context.own.get(KeptThings).store.get(name)
    if isinstance(deleted, Failure):
        return deleted
    if deleted is not None:
        return refusal("session_gone", "That session was deleted.")
    return refusal("no_such", "No session has that id.")


async def _starts_run(
    context: LinkContext, session_id: str, head: int
) -> bool | Failure:
    # A message to a session with a run open joins that run.
    parts = context.feed.parts
    fold = await built_fold(parts.log, parts.outside, session_id, head + 1)
    if isinstance(fold, Failure):
        return fold
    return fold.run is None or fold.run.state == "ended"

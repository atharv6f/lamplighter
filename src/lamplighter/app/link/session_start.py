"""`session.start`: a new chat, saved with its first message so it is never empty."""

from dataclasses import replace

from lamplighter.app.link.act_runner import Plan, Saved, SavedRefusal
from lamplighter.app.link.chat_parts import ChatParts
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.mac_rows import MAC_CHANNEL, mac_message, unfit, why_it_ends
from lamplighter.core.event_types import MODE_CHANGED, READ_VERSION
from lamplighter.core.link import (
    Outside,
    StateFacts,
    new_fold,
    session_state,
    waiting_session,
)
from lamplighter.ports import (
    ActChange,
    Failure,
    NewEvent,
    SideLogEvents,
    inbound_event_id,
    session_id_for,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal, refusal

_NO_FOLDERS_YET = "folder: this service does not file a new chat in a folder yet."


async def session_start(
    context: LinkContext, params: records.SessionStartParams, client: str
) -> Plan | Refusal | Failure:
    """Plan a new chat: its first message's inbox row, and its mode in its side log.

    The session's id is made from the request's, as a phone's session is
    made from its message, so a repeat names the same session. Its mode,
    yours or else your default now, is saved beside the row, and the lane
    starts the session in it. Refused as `session.send` is for a message
    the inbox would not take. At the cap, or private with the model on
    this Mac down, the chat is saved and the answer says so. A chat to be
    filed in a folder is refused for now.
    """
    if params.folder is not None:
        # Filing comes with the folders' own calls, which this service does
        # not serve yet: a chat is never filed in a folder that may not be.
        return refusal("bad_request", _NO_FOLDERS_YET)
    parts = context.own.get(ChatParts)
    session_id = session_id_for(MAC_CHANNEL, params.request_id)
    now = utc_text(context.clock.now())
    row = mac_message(
        params.request_id, session_id, params.private, params.text, params.skill, now
    )
    problem = unfit(row, parts.max_record_bytes)
    if problem is not None:
        return problem
    service = await context.feed.parts.service_now()
    if isinstance(service, Failure):
        return service
    mode = params.mode or context.default_mode()
    side = replace(new_fold(session_id, Outside()), changed_mode=mode)
    facts = StateFacts(
        safe=service.safe, waiting=True, carried=False, asking=False, working=False
    )
    session = replace(waiting_session(row, side, mode), state=session_state(facts))
    result = records.SessionStartReturns(
        session=session,
        message=inbound_event_id(MAC_CHANNEL, params.request_id),
        kept=service.safe,
        at_pos=0,
    )
    started = _mode_set(session_id, mode, client, now)
    change = ActChange(
        side_logs=(SideLogEvents(session_id, (started,)),), accept=(row,)
    )

    async def starts_run() -> bool:
        return True

    why = (
        None if service.safe else await why_it_ends(context, params.private, starts_run)
    )
    if isinstance(why, Failure):
        return why
    way = Saved(change, result) if why is None else SavedRefusal(change, why)
    return Plan(way, state="", session_id=session_id)


def _mode_set(
    session_id: str, mode: records.PermissionMode, client: str, at: str
) -> NewEvent:
    # The new session's first mode: it was in none before.
    payload: JsonObject = {
        "session": session_id,
        "to": mode,
        "was": None,
        "by": "you",
        "client": client,
    }
    return NewEvent(MODE_CHANGED, READ_VERSION[MODE_CHANGED], payload, at)

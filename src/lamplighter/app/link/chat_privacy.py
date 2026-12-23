"""The act `session.set_private`: you turn Private on or off for a chat.

The change is a `privacy_changed` in the chat's side log, and holds from
its next run on. A run keeps what it started with, and a message sent
while it is open joins it, so nothing changes while a run is open or a
message waits: a message you sent as private never reaches a paid model
by joining a run that is not.
"""

import dataclasses
from collections.abc import Mapping

from lamplighter.app.link.act_runner import ActRow, Plan, Saved, Unchanged
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.session_now import session_now
from lamplighter.core.event_types import PRIVACY_CHANGED, READ_VERSION
from lamplighter.ports import (
    ActChange,
    Failure,
    LogUnchanged,
    NewEvent,
    SideLogEvents,
    utc_text,
)
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    Session,
    SessionSetPrivateParams,
    SessionSetPrivateReturns,
)

NOT_A_CHAT = "Private can be turned on or off only for a chat."
BUSY = "Private can't be changed until the reply is done."
ON_THE_PHONE = "This chat replies on your phone. Move it to this Mac first."


async def session_set_private(
    context: LinkContext, params: SessionSetPrivateParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan turning Private on or off for a chat with nothing at work in it."""
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    found = await session_now(context, params.session, head)
    if isinstance(found, Failure):
        return found
    if found is None:
        return refusal("no_such", "No session has that id.")
    session = found.session
    if session.private == params.private:
        return Unchanged(SessionSetPrivateReturns(session=session, at_pos=0))
    refused = _refused(session, params.private)
    if refused is not None:
        return refused
    events = await context.log.read(session.id, 0)
    if isinstance(events, Failure):
        return events
    # Only those up to `head`, where the session was seen at rest: a run
    # that starts after that is one the change would come too late for.
    seen = [event.seq for event in events if event.pos <= head]
    payload: JsonObject = {
        "session": session.id,
        "to": params.private,
        "client": client,
    }
    at = utc_text(context.clock.now())
    changed = NewEvent(PRIVACY_CHANGED, READ_VERSION[PRIVACY_CHANGED], payload, at)
    shown = dataclasses.replace(session, private=params.private)
    return Plan(
        Saved(
            ActChange(
                side_logs=(SideLogEvents(session.id, (changed,)),),
                holds=(LogUnchanged(session.id, seen[-1]),),
            ),
            SessionSetPrivateReturns(session=shown, at_pos=0),
            clash=refusal("run_open", BUSY),
        ),
        state="",
        session_id=session.id,
    )


def _refused(session: Session, private: bool) -> Refusal | None:
    if session.session_kind != "chat":
        return refusal("bad_request", NOT_A_CHAT)
    if session.state != "idle":
        return refusal("run_open", BUSY)
    if private and session.reply_place == "phone":
        return refusal("private_stays", ON_THE_PHONE)
    return None


ACTS: Mapping[str, ActRow] = {
    "session.set_private": ActRow(handler=session_set_private)
}

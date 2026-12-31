"""The act `session.set_answering`: how much a chat's model thinks, how long it answers.

The change is a `chat_answering_set` in the chat's side log. Each message is saved
with how it is to be answered, so a change holds from your next one on and a run
that is open goes on as it began. So it may be made at any time.
"""

import dataclasses
from collections.abc import Mapping

from lamplighter.app.link.act_runner import ActRow, Plan, Saved, Unchanged
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.session_now import session_now
from lamplighter.core.event_types import CHAT_ANSWERING_SET, READ_VERSION
from lamplighter.ports import (
    ActChange,
    Failure,
    HowToAnswer,
    NewEvent,
    SideLogEvents,
    utc_text,
)
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import (
    SessionSetAnsweringParams,
    SessionSetAnsweringReturns,
)

NOT_YOURS = "Only a session you send messages to has answers you can set."
# A chat on a repository too: how it answers changes nothing in its copy.
_YOURS = ("chat", "coding", "review", "job")


async def session_set_answering(
    context: LinkContext, params: SessionSetAnsweringParams, client: str
) -> Plan | Unchanged | Refusal | Failure:
    """Plan setting how the next messages of a chat are answered."""
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    found = await session_now(context, params.session, head)
    if isinstance(found, Failure):
        return found
    if found is None:
        return refusal("no_such", "No session has that id.")
    session = found.session
    if session.session_kind not in _YOURS:
        return refusal("bad_request", NOT_YOURS)
    shown = dataclasses.replace(
        session,
        thinking=params.thinking or session.thinking,
        answers=params.answers or session.answers,
    )
    result = SessionSetAnsweringReturns(session=shown, at_pos=0)
    if shown == session:
        return Unchanged(result)
    # Both are saved, so the newest event alone says how the chat answers.
    how = HowToAnswer(thinking=shown.thinking, answers=shown.answers)
    act = answering_set(session.id, how, client, utc_text(context.clock.now()))
    change = ActChange(side_logs=(SideLogEvents(session.id, (act,)),))
    return Plan(Saved(change, result), state="", session_id=session.id)


def answering_set(session_id: str, how: HowToAnswer, client: str, at: str) -> NewEvent:
    """Give the event that sets how the next messages of a chat are answered."""
    payload: JsonObject = {
        "session": session_id,
        "thinking": how.thinking,
        "answers": how.answers,
        "client": client,
    }
    return NewEvent(CHAT_ANSWERING_SET, READ_VERSION[CHAT_ANSWERING_SET], payload, at)


ACTS: Mapping[str, ActRow] = {
    "session.set_answering": ActRow(handler=session_set_answering)
}

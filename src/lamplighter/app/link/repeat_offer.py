"""Your answers to a chat's offer to keep going: the no, and whether a yes still fits.

A no is the act `session.decline_offer`. A yes is a message with the offer's id,
sent with `session.send`.
"""

import dataclasses
from collections.abc import Mapping

from lamplighter.app.link.act_runner import ActRow, Plan, Saved
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.session_now import session_now
from lamplighter.core.event_types import READ_VERSION, REPEAT_DECLINED
from lamplighter.ports import ActChange, Failure, NewEvent, SideLogEvents, utc_text
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

GONE = "That offer is gone."


async def session_decline_offer(
    context: LinkContext, params: records.SessionDeclineOfferParams, client: str
) -> Plan | Refusal | Failure:
    """Plan your no: a `repeat_declined` in the chat's side log.

    `not_open` when the offer is gone, as after your next message.
    """
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    found = await session_now(context, params.session, head)
    if isinstance(found, Failure):
        return found
    if found is None:
        return refusal("no_such", "No session has that id.")
    session = found.session
    if session.offer is None or session.offer.id != params.offer:
        return refusal("not_open", GONE)
    declined = NewEvent(
        REPEAT_DECLINED,
        READ_VERSION[REPEAT_DECLINED],
        {"session": session.id, "offer": params.offer, "client": client},
        utc_text(context.clock.now()),
    )
    shown = dataclasses.replace(session, offer=None)
    return Plan(
        Saved(
            ActChange(side_logs=(SideLogEvents(session.id, (declined,)),)),
            records.SessionDeclineOfferReturns(session=shown, at_pos=0),
        ),
        state="",
        session_id=session.id,
    )


ACTS: Mapping[str, ActRow] = {
    "session.decline_offer": ActRow(handler=session_decline_offer)
}

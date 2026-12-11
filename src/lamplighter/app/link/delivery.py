"""The act `delivery.shown`: a client on the Mac showed a message to you.

On the Mac the watch's stream is the delivery. A client sends this for
each reply and notice it draws, and the first receipt marks the outbox row
sent. Every receipt is saved with its request, so a repeat gives the same
answer.
"""

from collections.abc import Mapping

from lamplighter.app.link.act_runner import ActRow, Plan, Saved
from lamplighter.app.link.context import LinkContext
from lamplighter.core import MAC_CHANNEL
from lamplighter.ports import ActChange, DeliveryReceipt, Failure, SentMark, utc_text
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_records import DeliveryShownParams, DeliveryShownReturns


async def delivery_shown(
    context: LinkContext, params: DeliveryShownParams, client: str
) -> Plan | Refusal | Failure:
    """Mark the row sent when the link's clients show it.

    A row on the phone, or a terminal's, is marked by its channel's own
    sending.
    The store leaves a row already sent or given up as it is, which is how
    a second client's receipt, or one after the sender marked the row,
    changes nothing.
    """
    del client
    row = await context.outbox.row(params.out_id)
    if isinstance(row, Failure):
        return row
    if row is None:
        return refusal("no_such", "No message to you has that id.")
    on_the_link = await context.places.on_the_link(row.session_id, row.place)
    if isinstance(on_the_link, Failure):
        return on_the_link
    state = f"{row.out_id}/{row.state}"
    result = DeliveryShownReturns(at_pos=0)
    if not on_the_link:
        return Plan(Saved(ActChange(), result), state=state)
    at = utc_text(context.clock.now())
    mark = SentMark(params.out_id, DeliveryReceipt(at=at, channel=MAC_CHANNEL))
    return Plan(Saved(ActChange(mark_sent=mark), result), state=state)


async def _told(
    context: LinkContext, params: DeliveryShownParams, answer: JsonObject
) -> JsonObject:
    # The status counts the replies waiting on the Mac, and no event
    # carries a receipt.
    del params
    context.signals.status_changed()
    return answer


ACTS: Mapping[str, ActRow] = {
    "delivery.shown": ActRow(handler=delivery_shown, after_save=_told)
}

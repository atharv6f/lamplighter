"""The fold's cases for a chat's offer to do the same again every week.

It stands under the newest reply only: your no takes it away, and so does your
next message, whatever it says.
"""

from dataclasses import replace

from lamplighter.core.harness_texts import yes_to_every_week
from lamplighter.core.link.marked_text import marked
from lamplighter.core.link.session_fold import Folded, SessionFold
from lamplighter.ports import Event
from lamplighter.ports import owner_records as records


def repeat_offered(fold: SessionFold, event: Event) -> Folded | None:
    """Put the offer on the session, or place nothing that is not one of its."""
    payload = event.payload
    weekday, times, until = (payload.get(key) for key in ("weekday", "times", "until"))
    if fold.session is None or payload.get("session") != fold.session_id:
        return None
    if not isinstance(weekday, str) or not isinstance(times, int):
        return None
    if until is not None and not isinstance(until, str):
        return None
    offer = records.RepeatOffer(
        id=event.event_id,
        weekday=weekday,
        times=times,
        # The model on this Mac wrote the end, and the harness the message.
        until=None if until is None else marked(until, "model"),
        yes=marked(yes_to_every_week(weekday, until), "harness"),
        at=event.at,
    )
    return _with_offer(Folded(fold, (), True), offer)


def repeat_declined(fold: SessionFold, event: Event) -> Folded | None:
    """Take the offer away that the owner said no to."""
    if fold.session is None or fold.session.offer is None:
        return None
    if event.payload.get("offer") != fold.session.offer.id:
        return None
    return _with_offer(Folded(fold, (), True), None)


def without_offer(folded: Folded) -> Folded:
    """Take away an offer that a message of the session came after."""
    session = folded.fold.session
    if session is None or session.offer is None:
        return folded
    return _with_offer(folded, None)


def _with_offer(folded: Folded, offer: records.RepeatOffer | None) -> Folded:
    fold = folded.fold
    if fold.session is None:
        raise ValueError("only a session that began has an offer")
    session = replace(fold.session, offer=offer)
    change = records.SessionChange(session=session)
    return Folded(replace(fold, session=session), (*folded.changes, change), True)

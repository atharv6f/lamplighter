"""When a notice was first shown: the earliest receipt of either of its rows."""

from collections.abc import Sequence

from lamplighter.app.link.tell import Told
from lamplighter.core.event_types import NOTICE_SAVED
from lamplighter.ports import (
    Event,
    EventLog,
    Failure,
    Outbox,
    phone_copy_out_id,
    service_session_id,
)


async def first_shown(
    log: EventLog, outbox: Outbox, told: Told
) -> str | None | Failure:
    """Give when the notice told for `told`'s episode was first shown.

    A notice is shown when either of its rows is sent: the Mac's when a
    client sends back its receipt, the phone's when the phone's channel
    took it. The earlier of the two is given, in the saved time form. None
    while neither is sent, and while no notice of that episode is saved.
    """
    events = await log.read(service_session_id(), 0)
    if isinstance(events, Failure):
        return events
    saved = _saved(events, told)
    if saved is None:
        return None
    shown: list[str] = []
    for out_id in _out_ids(saved):
        row = await outbox.row(out_id)
        if isinstance(row, Failure):
            return row
        # A row has its send time once it is sent, and never before.
        if row is not None and row.sent_at is not None:
            shown.append(row.sent_at)
    # Times in the saved form sort as text in time order.
    return min(shown, default=None)


def _saved(events: Sequence[Event], told: Told) -> Event | None:
    # The newest notice of the same kind, subject and episode. A teller saves
    # an episode once, so there is one unless a store was copied by hand.
    for event in reversed(events):
        payload = event.payload
        if (
            event.type == NOTICE_SAVED
            and payload.get("notice_kind") == told.kind
            and payload.get("about") == dict(told.about)
            and payload.get("episode") == told.episode
        ):
            return event
    return None


def _out_ids(saved: Event) -> list[str]:
    # The Mac's row, then the phone's when the notice went there too.
    out_id = saved.payload.get("out_id")
    if not isinstance(out_id, str):
        raise ValueError(f"notice event {saved.seq} has no out id")
    if saved.payload.get("to_phone") is True:
        return [out_id, phone_copy_out_id(out_id)]
    return [out_id]

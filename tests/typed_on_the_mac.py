"""A made-up store's terminal lines moved to the Mac, as the owner link saves them.

The checker's made-up runs were written for the old terminal chat. A line
typed on the owner link is saved on the `mac` channel instead, so its
inbox row and every event id made from it change with it.
"""

import dataclasses

from lamplighter.core import MAC_CHANNEL
from lamplighter.ports import Event, JsonValue, inbound_event_id
from tests.invariants import InboxRow, Saved

_TERMINAL = "terminal"


def typed_on_the_mac(saved: Saved) -> Saved:
    """Give `saved` with each line typed at the terminal typed on the Mac instead."""
    moved = {
        inbound_event_id(_TERMINAL, row.inbound.native_id): inbound_event_id(
            MAC_CHANNEL, row.inbound.native_id
        )
        for row in saved.inbox
        if row.inbound.channel == _TERMINAL
    }
    return dataclasses.replace(
        saved,
        inbox=tuple(_row(row) for row in saved.inbox),
        events={
            session_id: tuple(_event(event, moved) for event in events)
            for session_id, events in saved.events.items()
        },
    )


def _row(row: InboxRow) -> InboxRow:
    if row.inbound.channel != _TERMINAL:
        return row
    inbound = dataclasses.replace(row.inbound, channel=MAC_CHANNEL)
    return dataclasses.replace(row, inbound=inbound)


def _event(event: Event, moved: dict[str, str]) -> Event:
    payload: dict[str, JsonValue] = {
        key: moved.get(value, value) if isinstance(value, str) else value
        for key, value in event.payload.items()
    }
    if payload.get("channel") == _TERMINAL:
        payload["channel"] = MAC_CHANNEL
    return dataclasses.replace(
        event,
        event_id=moved.get(event.event_id, event.event_id),
        cause=None if event.cause is None else moved.get(event.cause, event.cause),
        payload=payload,
    )

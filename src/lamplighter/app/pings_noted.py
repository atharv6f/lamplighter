"""The record of a start that pings the heartbeat, which the account of what left reads.

Each ping is too small and too frequent to save. A start saves once that
pinging began, how often, and when the process before it was last alive,
which is where the stretch before ends. The account counts the pings of
each stretch from that schedule.
"""

from datetime import datetime

from lamplighter.adapters.heartbeat_ping import PING_HOST
from lamplighter.app.heartbeat_watch import PING_EVERY_S
from lamplighter.core.deleted_session import service_session_started
from lamplighter.core.event_types import PINGS_BEGAN, READ_VERSION
from lamplighter.ports import ActChange, NewEvent, ServiceEvents, utc_text
from lamplighter.ports.json_value import JsonObject


def pings_began(at: str, alive_before: datetime | None) -> ActChange:
    """Give the change that saves a start's pinging, in the service's own session.

    `alive_before` is the last heartbeat of the process before, or None when
    none was ever written.
    """
    payload: JsonObject = {
        "every_s": int(PING_EVERY_S),
        "to": PING_HOST,
        "alive_before": None if alive_before is None else utc_text(alive_before),
    }
    saved = NewEvent(PINGS_BEGAN, READ_VERSION[PINGS_BEGAN], payload, at)
    return ActChange(service=ServiceEvents(service_session_started(at), (saved,)))

"""Adds up what a session's model calls cost, from its saved replies."""

import asyncio
from pathlib import Path

from lamplighter.adapters.sqlite import SqliteEventLog, open_database
from lamplighter.ports import Failure

MOST_RECORD_BYTES = 4_194_304


def spent(store: Path, session: str) -> int:
    """Give the micro-dollars the session's model replies cost, as saved.

    A reply with no known price counts as nothing, and is said.
    """
    connection = open_database(store / "state.db", 5.0)
    if isinstance(connection, Failure):
        raise SystemExit(connection.message)
    try:
        log = SqliteEventLog(connection, {}, MOST_RECORD_BYTES)
        events = asyncio.run(log.read(session, 0))
    finally:
        connection.close()
    if isinstance(events, Failure):
        raise SystemExit(events.message)
    total = 0
    for event in events:
        if event.type != "model_response":
            continue
        cost = event.payload.get("cost_micro_dollars")
        if isinstance(cost, int):
            total += cost
        else:
            print(f"A reply at seq {event.seq} has no known price.")
    print(f"Spent ${total / 1e6:.4f} on {session}.")
    return total

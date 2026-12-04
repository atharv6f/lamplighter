"""Adds up what a session's model calls cost, from its saved replies."""

from pathlib import Path

from scripts.measure.store_reading import read_session


def spent(store: Path, session: str) -> int:
    """Give the micro-dollars the session's model replies cost, as saved.

    A reply with no known price counts as nothing, and is said.
    """
    total = 0
    for event in read_session(store, session):
        if event.type != "model_response":
            continue
        cost = event.payload.get("cost_micro_dollars")
        if isinstance(cost, int):
            total += cost
        else:
            print(f"A reply at seq {event.seq} has no known price.")
    print(f"Spent ${total / 1e6:.4f} on {session}.")
    return total

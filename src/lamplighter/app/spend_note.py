"""The event that saves what work outside a run spent, so the day's caps count it."""

from lamplighter.core.event_types import READ_VERSION, SPEND_NOTED
from lamplighter.ports import JsonObject, NewEvent


def spend_noted(micro_dollars: int | None, runs: int, by: str, at: str) -> NewEvent:
    """Give a `spend_noted` of what `by` spent, and the runs it counts as.

    `micro_dollars` is None for a call whose cost is not known: the caps
    count it as a call with no price, never as free.
    """
    payload: JsonObject = {"micro_dollars": micro_dollars, "runs": runs, "by": by}
    return NewEvent(SPEND_NOTED, READ_VERSION[SPEND_NOTED], payload, at)

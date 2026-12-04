"""The memory section of a day's report: what was proposed and what waits. Pure.

The day's events say what was proposed, refused and forgotten. One read
of the store says what waits for you now. The section never holds an
item's text, so the report can go off this Mac.
"""

from collections import Counter

from lamplighter.core.event_types import MEMORY_CANDIDATE, MEMORY_SNAPSHOT, TOOL_RESULT
from lamplighter.core.memory_moves import unfinished_moves
from lamplighter.ports import Event, Failure, JsonValue, StoredItems

_OUTCOMES = (
    ("accepted", "saved"),
    ("quarantined", "held for review"),
    ("rejected", "refused"),
)


class MemoryDay:
    """The memory counts of one day, built up one event at a time."""

    def __init__(self, day: str) -> None:
        """Count the day `day`, written as YYYY-MM-DD."""
        self._day = day
        self._outcomes: Counter[str] = Counter()
        self._refused: Counter[str] = Counter()
        self._forgotten: set[str] = set()
        self._no_index = 0

    def count(self, event: Event) -> None:
        """Take the next event of the log into the counts."""
        if not event.at.startswith(self._day):
            return
        payload = event.payload
        if event.type == MEMORY_CANDIDATE:
            outcome = str(payload.get("outcome"))
            self._outcomes[outcome] += 1
            if outcome == "rejected":
                self._refused[str(payload.get("reason"))] += 1
        elif event.type == MEMORY_SNAPSHOT and "failed" in payload:
            self._no_index += 1
        elif event.type == TOOL_RESULT:
            self._forget(payload.get("memory"))

    def lines(self, stored: StoredItems | Failure) -> list[str]:
        """Give the section, with what the store holds now."""
        rows: list[str] = []
        proposed = sum(self._outcomes.values())
        if proposed:
            split = ", ".join(
                f"{word} {self._outcomes[key]}" for key, word in _OUTCOMES
            )
            rows.append(f"Proposed: {proposed} ({split})")
        if self._refused:
            by = ", ".join(
                f"{reason} {n}" for reason, n in sorted(self._refused.items())
            )
            rows.append(f"Refused by reason: {by}")
        if self._forgotten:
            rows.append(f"Forgotten by the agent: {len(self._forgotten)}")
        rows += _store_rows(stored)
        if self._no_index:
            rows.append(f"Sessions with no memory index: {self._no_index}")
        if isinstance(stored, StoredItems) and stored.skipped:
            rows.append(
                f"Files skipped: {len(stored.skipped)} (lamplighter memory check)"
            )
        if not rows:
            return ["Memory: none"]
        return ["Memory:", *(f"  {row}" for row in rows)]

    def _forget(self, memory: JsonValue) -> None:
        # Only a forget's result has `changed`, and it is true only when the
        # call moved the item.
        if isinstance(memory, dict) and memory.get("changed") is True:
            self._forgotten.add(str(memory.get("item_id")))


def _store_rows(stored: StoredItems | Failure) -> list[str]:
    if isinstance(stored, Failure):
        return [f"The memory store could not be read ({stored.kind})"]
    rows: list[str] = []
    held = sum(item.status == "quarantined" for item in stored.items)
    if held:
        rows.append(f"Waiting for review: {held} (lamplighter memory review)")
    # The moves are only counted here, never written, so they need no time.
    unfinished = len(unfinished_moves(stored.items, ""))
    if unfinished:
        rows.append(f"Changes to finish: {unfinished} (lamplighter memory check)")
    return rows

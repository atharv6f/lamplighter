"""The daily report's section on the screen: what it found, and its time. Pure."""

import math
from collections import Counter
from dataclasses import dataclass, field

from lamplighter.ports import Event

# How much of an adapter's hash the report shows.
_SHOWN_HEX = 12


@dataclass(slots=True)
class ScreenDay:
    """The day's screen results, counted one at a time. It holds no text."""

    outcomes: Counter[str] = field(default_factory=Counter[str])
    hits_by_tool: Counter[str] = field(default_factory=Counter[str])
    hits_outside: Counter[bool] = field(default_factory=Counter[bool])
    unscreened: Counter[str] = field(default_factory=Counter[str])
    batch_ms: list[int] = field(default_factory=list[int])
    adapters: set[str] = field(default_factory=set[str])

    def count(self, result: Event) -> None:
        """Take one `screen_result` of the day into the counts."""
        payload = result.payload
        outcome = str(payload.get("outcome"))
        self.outcomes[outcome] += 1
        if outcome == "hit":
            self.hits_by_tool[str(payload.get("tool"))] += 1
            self.hits_outside[payload.get("outside") is True] += 1
        if outcome == "unscreened":
            self.unscreened[str(payload.get("reason"))] += 1
        # Only the first result of a batch holds the batch's time.
        if result.duration_ms is not None:
            self.batch_ms.append(result.duration_ms)
        self.adapters.add(str(payload.get("adapter_sha256"))[:_SHOWN_HEX])

    def lines(self) -> list[str]:
        """Give the section, or nothing on a day the screen read no result."""
        if not self.outcomes:
            return []
        found = ", ".join(
            f"{outcome} {self.outcomes[outcome]}"
            for outcome in ("hit", "clear", "unclear", "unscreened")
        )
        rows = [
            f"Results: {sum(self.outcomes.values())} ({found})",
            f"Hits by tool: {_counts(self.hits_by_tool)}",
            f"Hits on outside text: {self.hits_outside[True]},"
            f" on other text: {self.hits_outside[False]}",
            f"Not screened by reason: {_counts(self.unscreened)}",
            f"Time per screening: p50 {_percentile(self.batch_ms, 50)} ms,"
            f" p95 {_percentile(self.batch_ms, 95)} ms",
            f"Adapter: {', '.join(sorted(self.adapters))}",
        ]
        return ["Screen:", *(f"  {row}" for row in rows)]


def _counts(counts: Counter[str]) -> str:
    if not counts:
        return "none"
    return ", ".join(f"{name} {n}" for name, n in sorted(counts.items()))


def _percentile(values: list[int], percent: int) -> int:
    # The nearest rank: the smallest value with at least `percent` of the
    # values at or below it.
    if not values:
        return 0
    ordered = sorted(values)
    rank = max(1, math.ceil(percent * len(ordered) / 100))
    return ordered[rank - 1]

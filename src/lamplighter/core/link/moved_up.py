"""Which runs moved up to a paid model, and why, for the models and usage pages."""

from collections import Counter
from collections.abc import Iterable

from lamplighter.core.run_summary import moves_up
from lamplighter.ports import RUN_STARTED, Event


def moves_up_by_reason(
    events: Iterable[Event], since: str, paid: frozenset[str]
) -> Counter[str]:
    """Count the runs started at `since` or after that moved up to a model in `paid`.

    Each run counts once, under the signal of its first move to a paid
    model, as the run's summary reads a move: also when it moved up
    between models on this Mac first. `since` is a saved time's text.
    """
    by_run: dict[str, list[Event]] = {}
    started: list[str] = []
    for event in events:
        if event.run_id is None:
            continue
        if event.type == RUN_STARTED and event.at >= since:
            started.append(event.run_id)
        by_run.setdefault(event.run_id, []).append(event)
    counted: Counter[str] = Counter()
    for run in started:
        first = next(
            (move for move in moves_up(by_run[run]) if move.model in paid), None
        )
        if first is not None:
            counted[first.reason] += 1
    return counted


def runs_moved_up(events: Iterable[Event], since: str, paid: frozenset[str]) -> int:
    """Count the runs started at `since` or after that moved up to a model in `paid`."""
    return sum(moves_up_by_reason(events, since, paid).values())

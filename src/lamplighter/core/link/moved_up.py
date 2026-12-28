"""How many runs moved up to a paid model, for the models page."""

from collections.abc import Iterable

from lamplighter.core.run_summary import moves_up
from lamplighter.ports import RUN_STARTED, Event


def runs_moved_up(events: Iterable[Event], since: str, paid: frozenset[str]) -> int:
    """Count the runs started at `since` or after that moved up to a model in `paid`.

    Each run counts once, as the run's summary reads a move: also when it
    moved up between models on this Mac first. `since` is a saved time's text.
    """
    by_run: dict[str, list[Event]] = {}
    started: list[str] = []
    for event in events:
        if event.run_id is None:
            continue
        if event.type == RUN_STARTED and event.at >= since:
            started.append(event.run_id)
        by_run.setdefault(event.run_id, []).append(event)
    return sum(
        any(move.model in paid for move in moves_up(by_run[run])) for run in started
    )

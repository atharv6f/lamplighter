"""A session's timeline: every item its events made, as each now is, and a page of it.

The read folds the session's events with the same fold the stream uses,
and keeps the changes, so an item read here and an item that came on the
stream are the same record.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace

from lamplighter.core.event_types import RUN_SEEN
from lamplighter.core.link.project_run import seen_runs
from lamplighter.core.link.projector import fold
from lamplighter.core.link.session_fold import SessionFold
from lamplighter.ports import Event
from lamplighter.ports import owner_records as records


@dataclass(frozen=True, slots=True)
class Timeline:
    """A session's fold after its events, its items and its runs.

    `items` are in the order each was first made, each as its newest
    change left it. An item is never dropped, so an item's place in this
    order never moves, and a page's cursor can be its place. `runs` holds
    each run as its newest change left it, by its id.
    """

    fold: SessionFold
    items: tuple[records.Item, ...]
    runs: Mapping[records.RunId, records.Run]


def timeline_of(state: SessionFold, events: Iterable[Event]) -> Timeline:
    """Fold the events, in order, keeping every item and run they changed."""
    # A dict keeps a key where it was first put when its value is replaced,
    # which is the order of first appearance.
    items: dict[str, records.Item] = {}
    runs: dict[records.RunId, records.Run] = {}
    for event in events:
        folded = fold(state, event)
        state = folded.fold
        for change in folded.changes:
            if isinstance(change, records.ItemChange):
                items[change.item.id] = change.item
            elif isinstance(change, records.RunChange):
                runs[change.run.id] = change.run
        if event.type == RUN_SEEN:
            _mark_seen(runs, seen_runs(event))
    return Timeline(state, tuple(items.values()), runs)


def _mark_seen(runs: dict[records.RunId, records.Run], seen: frozenset[str]) -> None:
    # The fold marks only the newest run, the one it holds. An older run
    # the mark names ended long ago and no event changes it again, so it
    # is marked here, where its record is kept.
    for run_id in seen & runs.keys():
        runs[run_id] = replace(runs[run_id], seen=True)


def page_before(count: int, limit: int, before: int | None) -> range:
    """Give the places of the page that ends before `before`, or of the newest."""
    end = count if before is None else min(before, count)
    return range(max(0, end - limit), end)


def page_around(count: int, limit: int, place: int) -> range:
    """Give the places of a page with the item at `place` in its middle.

    Near either end of the timeline the page is moved in, so it is full
    whenever the timeline has `limit` items.
    """
    start = max(0, min(place - limit // 2, count - limit))
    return range(start, min(count, start + limit))


def runs_of(
    timeline: Timeline, items: Iterable[records.Item]
) -> tuple[records.Run, ...]:
    """Give each run these items belong to once, in the order the items name them."""
    named = dict.fromkeys(run for run in map(_run_of, items) if run is not None)
    # An item can name a run whose start the fold could not place, and a
    # read never fails on what was saved, so such a run is left out.
    return tuple(timeline.runs[run] for run in named if run in timeline.runs)


def _run_of(item: records.Item) -> records.RunId | None:
    # An undo is the owner's own act between runs, so it has no run.
    return None if isinstance(item, records.UndoItem) else item.run

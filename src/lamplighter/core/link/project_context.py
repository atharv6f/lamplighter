"""The fold's cases for a session's text made shorter for the model to read on.

A trim cuts older tool results short and a summary sums up older parts,
in what the model is shown only. Each puts a mark in the timeline at the
place it happened, so you can see where the model's view changed.
"""

from lamplighter.core import harness_texts
from lamplighter.core.link.marked_text import marked
from lamplighter.core.link.project_run import totals_moved
from lamplighter.core.link.session_fold import Folded, SessionFold
from lamplighter.core.reductions import summary_of
from lamplighter.core.reply import Reply
from lamplighter.ports import Event, from_stored
from lamplighter.ports import owner_records as records


def context_trimmed(fold: SessionFold, event: Event) -> Folded | None:
    """Mark the place where older tool results were cut short."""
    if fold.session is None:
        return None
    return _marked(fold, event, harness_texts.CONTEXT_TRIMMED, ())


def compaction(fold: SessionFold, event: Event) -> Folded | None:
    """Give the run's totals again, and mark the place a summary was made.

    A summary call that gave no summary shortened nothing, so it puts no
    mark; the run's totals still count its cost.
    """
    moved = totals_moved(fold, event)
    if moved is None or summary_of(from_stored(Reply, event.payload)) is None:
        return moved
    return _marked(moved.fold, event, harness_texts.CONTEXT_SUMMED_UP, moved.changes)


def _marked(
    fold: SessionFold,
    event: Event,
    line: str,
    changes: tuple[records.Change, ...],
) -> Folded:
    marker = records.MarkerItem(
        id=event.event_id,
        run=event.run_id,
        at=event.at,
        marker="context_shortened",
        line=marked(line, "harness"),
    )
    item = records.ItemChange(session=fold.session_id, item=marker)
    return Folded(fold, (*changes, item), True)

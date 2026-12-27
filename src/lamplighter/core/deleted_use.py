"""What a deleted chat had spent, kept with no name so past days still add up.

The money is spent, so it stays in its day's count. It is saved on the event
that says the chat was deleted, by the quarter of an hour, since a day starts
on a quarter of an hour in every time zone. No word, name or tool of the chat
is in it.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import cast

from lamplighter.core.event_types import SESSION_BROUGHT_BACK, SESSION_DELETED
from lamplighter.core.use_record import (
    UNNAMED_MODEL,
    ModelName,
    runs_of,
    work_of,
)
from lamplighter.ports import Event, JsonObject

_QUARTER_MS = 15 * 60 * 1_000


@dataclass(frozen=True, slots=True)
class Spent:
    """What was spent in one quarter of an hour on one model, by nobody named.

    `at` is the quarter's start in ms, and `ms` how long the work took.
    `unpriced` counts the model calls with no price. `runs` are those the day's
    limit counts, which name no model.
    """

    at: int
    model: ModelName
    micro_dollars: int = 0
    unpriced: int = 0
    runs: int = 0
    ms: int = 0


def spent_by(events: Iterable[Event]) -> tuple[Spent, ...]:
    """Add up what a session's own events say it spent, oldest first."""
    rows: dict[tuple[int, str], Spent] = {}

    def add(at: int, more: Spent) -> None:
        quarter = at - at % _QUARTER_MS
        key = (quarter, more.model.name)
        row = rows.get(key, Spent(quarter, more.model))
        rows[key] = replace(
            row,
            micro_dollars=row.micro_dollars + more.micro_dollars,
            unpriced=row.unpriced + more.unpriced,
            runs=row.runs + more.runs,
            ms=row.ms + more.ms,
        )

    for run in runs_of(events).values():
        if run.counts_as_one:
            add(run.started, Spent(0, UNNAMED_MODEL, runs=1))
        for call in run.models:
            unpriced = int(call.cost is None)
            add(call.at, Spent(0, call.model, call.cost or 0, unpriced))
        for work in work_of(run):
            add(work.at, Spent(0, work.model, ms=work.ms))
    return tuple(rows[key] for key in sorted(rows))


def spent_payload(spent: Sequence[Spent]) -> list[JsonObject]:
    """Give the rows as they are saved on the event of the delete."""
    return [
        {
            "at": row.at,
            "model": row.model.name,
            "label": row.model.label,
            "micro_dollars": row.micro_dollars,
            "unpriced": row.unpriced,
            "runs": row.runs,
            "ms": row.ms,
        }
        for row in spent
    ]


def spent_before_delete(deleted: Event) -> tuple[Spent, ...]:
    """Read the rows back from the event of a delete."""
    rows = cast(list[Mapping[str, object]], deleted.payload["spent"])
    return tuple(
        Spent(
            at=cast(int, row["at"]),
            model=ModelName(cast(str, row["model"]), cast(str, row["label"])),
            micro_dollars=cast(int, row["micro_dollars"]),
            unpriced=cast(int, row["unpriced"]),
            runs=cast(int, row["runs"]),
            ms=cast(int, row["ms"]),
        )
        for row in rows
    )


def deletes_in_force(events: Sequence[Event]) -> list[Event]:
    """Give the deletes of the service's own events that were not taken back."""
    back = {
        str(each.payload["session"]): each.pos
        for each in events
        if each.type == SESSION_BROUGHT_BACK
    }
    return [
        each
        for each in events
        if each.type == SESSION_DELETED
        and each.pos > back.get(str(each.payload["session"]), 0)
    ]

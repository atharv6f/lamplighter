"""The capability `experiments`: the bench's book of experiments, as the app reads it.

An experiment is a plan row of the book, and what came after it under
the same name: each side's run sets and the gate's decision. The book is
read whole, as the bench's own commands read it. Until the bench's
folder is made there is no book, and so no experiment. A book that
cannot be read is a fault, as any store that cannot be read is.
"""

import hashlib
from collections.abc import Mapping, Sequence

from lamplighter.app.link.context import LinkContext, MarkOf, ReadHandler
from lamplighter.app.link.wire_bench import BenchBook
from lamplighter.core.link import marked
from lamplighter.ports import (
    DecisionRow,
    Failure,
    LedgerRow,
    PlanRow,
    RunSetRow,
    canonical_json,
    saved_json,
    to_plain,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_link import FRAME_BYTES, PAGE, Refusal, refusal

# The most bytes an experiment's rows take in one answer. A row past them
# is named and not shown, as a payload too large is in the log's events.
ROWS_BYTES = FRAME_BYTES // 2

NO_EXPERIMENT = "No experiment in the book has that id."
BAD_CURSOR = "cursor: not one this service gave."
BAD_LIMIT = "limit: must be 1 or more."


async def experiment_list(
    context: LinkContext, params: records.ExperimentListParams
) -> records.ExperimentListReturns | Refusal | Failure:
    """Give a page of the book's experiments, newest first.

    The cursor is the id of the last experiment of the page before.
    """
    if params.limit is not None and params.limit < 1:
        return refusal("bad_request", BAD_LIMIT)
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    rows = await book_rows(context)
    if isinstance(rows, Failure):
        return rows
    plans = [row for row in reversed(rows) if isinstance(row, PlanRow)]
    start = 0
    if params.cursor is not None:
        ids = [plan.experiment for plan in plans]
        if params.cursor not in ids:
            return refusal("bad_request", BAD_CURSOR)
        start = ids.index(params.cursor) + 1
    limit = min(params.limit or PAGE, PAGE)
    page = plans[start : start + limit]
    more = start + limit < len(plans)
    return records.ExperimentListReturns(
        experiments=tuple(_experiment(plan, rows) for plan in page),
        next=page[-1].experiment if more and page else None,
        at_pos=at_pos,
    )


async def experiment_get(
    context: LinkContext, params: records.ExperimentGetParams
) -> records.ExperimentGetReturns | Refusal | Failure:
    """Give one experiment, every row the book has for it, and each changed task."""
    at_pos = await context.log.head()
    if isinstance(at_pos, Failure):
        return at_pos
    rows = await book_rows(context)
    if isinstance(rows, Failure):
        return rows
    plan = next(
        (
            row
            for row in rows
            if isinstance(row, PlanRow) and row.experiment == params.experiment
        ),
        None,
    )
    if plan is None:
        return refusal("no_such", NO_EXPERIMENT)
    own = [row for row in rows if row.experiment == params.experiment]
    decision = _decision(plan.experiment, rows)
    return records.ExperimentGetReturns(
        experiment=_experiment(plan, rows),
        rows=_shown_rows(own),
        changed_tasks=() if decision is None else _changed(decision),
        at_pos=at_pos,
    )


async def book_rows(context: LinkContext) -> Sequence[LedgerRow] | Failure:
    """Give the rows of the bench's book, or none before the bench's folder is made."""
    # A process given no book, as in a test, has no experiment either.
    book = context.own.find(BenchBook)
    if book is None or not book.folder.is_dir():
        return ()
    return await book.ledger.rows()


def _experiment(plan: PlanRow, rows: Sequence[LedgerRow]) -> records.Experiment:
    body = plan.body
    decision = _decision(plan.experiment, rows)
    decided: JsonObject = {} if decision is None else decision.body.decision
    what = f"{body.baseline.path} against {body.candidate.path}"
    return records.Experiment(
        id=plan.experiment,
        planned_at=plan.at,
        what=marked(what, "harness"),
        set=body.split,
        outcome=_text(decided.get("outcome")),
        why=_text(decided.get("why")),
        up=_whole(decided.get("tasks_up")),
        down=_whole(decided.get("tasks_down")),
        same=_whole(decided.get("tasks_same")),
        cost=_cost(plan.experiment, rows),
    )


def _decision(experiment: str, rows: Sequence[LedgerRow]) -> DecisionRow | None:
    # An experiment is decided once; a newer row would be the one in force.
    found = [
        r for r in rows if isinstance(r, DecisionRow) and r.experiment == experiment
    ]
    return found[-1] if found else None


def _cost(experiment: str, rows: Sequence[LedgerRow]) -> int | None:
    # What the experiment's run sets cost, or None when a trial of one had
    # no price, or none has run: a cost is never shown as less than it was.
    sets = [r for r in rows if isinstance(r, RunSetRow) and r.experiment == experiment]
    if not sets:
        return None
    total = 0
    for run_set in sets:
        spent = _whole(run_set.body.totals.get("micro_dollars"))
        if spent is None or run_set.body.totals.get("unpriced_trials") != 0:
            return None
        total += spent
    return total


def _changed(decision: DecisionRow) -> tuple[records.ChangedTask, ...]:
    changed = decision.body.decision.get("changed")
    if not isinstance(changed, list):
        return ()
    found: list[records.ChangedTask] = []
    for item in changed:
        if not isinstance(item, dict):
            continue
        task = item.get("task")
        if not isinstance(task, str):
            continue
        before = _passes(item.get("baseline_passes"), item.get("baseline_valid"))
        after = _passes(item.get("candidate_passes"), item.get("candidate_valid"))
        found.append(records.ChangedTask(task=task, before=before, after=after))
    return tuple(found)


def _passes(passes: JsonValue, valid: JsonValue) -> str:
    return f"{passes} of {valid} passed"


def _shown_rows(rows: Sequence[LedgerRow]) -> tuple[JsonValue, ...]:
    """Give each row as saved, while they fit the answer's room, then each named."""
    room = ROWS_BYTES
    shown: list[JsonValue] = []
    for row in rows:
        plain = to_plain(row)
        size = len(saved_json(plain))
        if size > room:
            plain = {
                "row_id": row.row_id,
                "kind": row.kind,
                "not_shown": f"This row is {size:,} bytes, too large to show here.",
            }
            size = len(saved_json(plain))
        room -= size
        shown.append(plain)
    return tuple(shown)


def _text(value: JsonValue) -> str | None:
    return value if isinstance(value, str) else None


def _whole(value: JsonValue) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


async def _experiments_rev(context: LinkContext) -> records.Rev | Failure:
    # The count of the book's rows and the hash of the newest: the book is
    # only added to, so any new row moves both.
    rows = await book_rows(context)
    if isinstance(rows, Failure):
        return rows
    newest = canonical_json(to_plain(rows[-1])) if rows else ""
    newest_hash = hashlib.sha256(newest.encode("utf-8")).hexdigest()
    mark = canonical_json([len(rows), newest_hash])
    return hashlib.sha256(mark.encode("utf-8")).hexdigest()


READS: Mapping[str, ReadHandler] = {
    "experiment.list": experiment_list,
    "experiment.get": experiment_get,
}

MARKS: Mapping[records.CollectionName, MarkOf] = {"experiments": _experiments_rev}

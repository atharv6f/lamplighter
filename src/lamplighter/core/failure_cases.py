"""Failure cases: how each is named, and the marks that keep one from the proposer.

A case is one failed run, named by a hash of where it came from, so it is
found again the same way and nothing is copied to keep it. Each failed
trial of a dev run set is a case.
"""

import hashlib
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Literal

from lamplighter.core.event_types import TOOL_RESULT
from lamplighter.ports import USER_MESSAGE, Event, RolloutRow, SourceRow, TagRow

type CaseSource = Literal["bench"]

CASE_ID_CHARS = 16
# A case's config is shown by the start of its id, as the rows show one.
CONFIG_CHARS = 12
KEPT_HERE = "kept on this Mac"
HELD_OUT_SOURCE = "held-out source"


@dataclass(frozen=True, slots=True)
class Case:
    """One failed run as the loop knows it.

    `run` says where it came from: `<run set>/<task>/<attempt>` for a
    trial. `when` is the run's date, UTC, with no time. `config` is the
    start of its config's id. `from_outside` says a message or a tool
    result of the run held text from outside this Mac. `held_out_source`
    says a held-out task was made from it. `failure_type` is your tag, or
    None.
    """

    case: str
    source: CaseSource
    run: str
    when: str
    config: str
    kept_here: bool
    from_outside: bool
    held_out_source: bool
    failure_type: str | None


def case_id(source: CaseSource, run: str) -> str:
    """Give the id of the case of a run: the start of a hash of where it came from."""
    text = f"case:{source}:{run}".encode()
    return hashlib.sha256(text).hexdigest()[:CASE_ID_CHARS]


def trial_run(run_set: str, task: str, attempt: int) -> str:
    """Give how a trial is named as the run of a case."""
    return f"{run_set}/{task}/{attempt}"


def holds_outside(event: Event) -> bool:
    """Say whether the event put text from outside this Mac before the model.

    A tool result is marked `tainted` when its tool taints, and `outside`
    when its text came from outside. A message is marked `outside` when it
    came from outside, whoever it says it is from. Each keeps its text,
    and what the run wrote after it, from the proposer.
    """
    payload = event.payload
    if event.type == USER_MESSAGE:
        return payload.get("outside") is True
    return event.type == TOOL_RESULT and (
        payload.get("tainted") is True or payload.get("outside") is True
    )


def ran_outside(events: Sequence[Event]) -> bool:
    """Say whether any message or tool result of the run held text from outside."""
    return any(holds_outside(event) for event in events)


def case_types(rows: Sequence[RolloutRow]) -> dict[str, str]:
    """Give each tagged case's failure type: the one its latest tag gave."""
    return {
        row.body.case: row.body.failure_type
        for row in rows
        if isinstance(row, TagRow) and row.body.case is not None
    }


def source_cases(rows: Sequence[RolloutRow], tasks: Collection[str]) -> frozenset[str]:
    """Give every case that a `source` row names for one of these bench tasks."""
    return frozenset(
        case
        for row in rows
        if isinstance(row, SourceRow) and row.body.task in tasks
        for case in row.body.cases
    )


def kept_from_proposer(case: Case) -> str | None:
    """Give why the proposer may never see the case, or None when it may.

    A kept case stays on this Mac's own records. A held-out source would
    let the proposer learn what a held-out task tests.
    """
    if case.kept_here:
        return KEPT_HERE
    if case.held_out_source:
        return HELD_OUT_SOURCE
    return None

"""What the loop has spent and used: the month's spend, the held-out uses, the room.

Each is read from the rows of the bench ledger, and the spend from the
rollout ledger's rows too, so a count can never drift from what was run.
A month is a UTC month, written `YYYY-MM`, the start of every row's `at`.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import cast

from lamplighter.ports import (
    CandidateRow,
    LedgerRow,
    PlanRow,
    ProposalRefusedRow,
    RolloutRow,
    RunSetRow,
    StartRow,
)

# The start of the name of every experiment `loop try` plans.
LOOP_EXPERIMENT = "loop-"


@dataclass(frozen=True, slots=True)
class HeldOutUses:
    """The held-out set's uses: in all, in the month, and since its last refresh.

    A use is an experiment with a side started on the held-out split, as
    the bench counts it. It is counted in the month of its first such start.
    """

    total: int
    this_month: int
    since_refresh: int


def month_of(at: str) -> str:
    """Give the UTC month of a row's time, as `YYYY-MM`."""
    return at[:7]


def month_spend(
    ledger: Sequence[LedgerRow], rollout: Sequence[RolloutRow], month: str
) -> int:
    """Give the loop's spend in the month, in micro-dollars.

    It is the cost of every run set of a `loop-` experiment written in the
    month, and the proposer's cost of every candidate and refused proposal
    written in it. A trial with no price adds nothing, so the sum is the
    least the loop spent: a run set's totals say how many were unpriced.
    """
    bench = sum(
        cast(int, row.body.totals["micro_dollars"])
        for row in ledger
        if isinstance(row, RunSetRow)
        and row.experiment.startswith(LOOP_EXPERIMENT)
        and month_of(row.at) == month
    )
    proposer = sum(
        row.body.proposer.micro_dollars
        for row in rollout
        if isinstance(row, CandidateRow | ProposalRefusedRow)
        and month_of(row.at) == month
    )
    return bench + proposer


def held_out_counts(
    ledger: Sequence[LedgerRow], month: str, refresh_new_tasks: int
) -> HeldOutUses:
    """Count the held-out set's uses, in all, in the month and since its last refresh.

    A refresh is a held-out plan with at least `refresh_new_tasks` tasks
    that no earlier held-out plan had. The uses since it are those first
    started after its plan row, in the ledger's order, which takes in its
    own experiment, and any planned before it but started after.
    """
    first_start: dict[str, tuple[int, str]] = {}
    for place, row in enumerate(ledger):
        if isinstance(row, StartRow) and row.body.split == "held_out":
            first_start.setdefault(row.experiment, (place, row.at))
    refreshed = _last_refresh(ledger, refresh_new_tasks)
    return HeldOutUses(
        total=len(first_start),
        this_month=sum(month_of(at) == month for _, at in first_start.values()),
        since_refresh=sum(place > refreshed for place, _ in first_start.values()),
    )


def room(ledger: Sequence[LedgerRow], config_id: str, task_set_hash: str) -> int | None:
    """Give how many held-out tasks the config's latest held-out run set left to gain.

    It counts the tasks of that run set, on this task set, with fewer
    passes than trials, an infra trial included. None when the config has
    no such run set. A keep needs tasks the candidate can do better on, so
    with too few the gate could never keep.
    """
    latest: Mapping[str, object] | None = None
    for row in ledger:
        if not isinstance(row, RunSetRow):
            continue
        run_set = row.body.run_set
        if (
            run_set.get("split") == "held_out"
            and run_set.get("portable_config_id") == config_id
            and run_set.get("task_set_hash") == task_set_hash
        ):
            latest = run_set
    if latest is None:
        return None
    trials = cast(Sequence[Mapping[str, object]], latest["trials"])
    passes: dict[str, int] = {}
    for trial in trials:
        task = cast(str, trial["task"])
        passes[task] = passes.get(task, 0) + (trial["outcome"] == "pass")
    full = cast(int, latest["trials_per_task"])
    return sum(count < full for count in passes.values())


def _last_refresh(ledger: Sequence[LedgerRow], refresh_new_tasks: int) -> int:
    # The place of the last held-out plan that refreshed the set, or -1 when
    # none did, so that every use counts since.
    seen: set[str] = set()
    last = -1
    for place, row in enumerate(ledger):
        if not (isinstance(row, PlanRow) and row.body.split == "held_out"):
            continue
        tasks = set(row.body.tasks)
        if len(tasks - seen) >= refresh_new_tasks:
            last = place
        seen |= tasks
    return last

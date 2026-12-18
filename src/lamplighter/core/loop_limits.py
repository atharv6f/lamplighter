"""What the loop has used: the month's spend, machine time, held-out uses, the room.

Each is read from the rows of the bench ledger, and the spend from the
rollout ledger's rows too, so a count can never drift from what was run.
A month is a UTC month, written `YYYY-MM`, the start of every row's `at`.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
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


def month_machine_seconds(ledger: Sequence[LedgerRow], month: str) -> int:
    """Give the seconds the loop's experiments ran in the month, whole ones.

    It is the time from start to end of every run set of a `loop-`
    experiment written in the month, as the job runner gave them. Run
    sets that ran side by side each count their own time, as each kept
    the Mac busy.
    """
    spans = (
        datetime.fromisoformat(row.body.ended_at)
        - datetime.fromisoformat(row.body.started_at)
        for row in ledger
        if isinstance(row, RunSetRow)
        and row.experiment.startswith(LOOP_EXPERIMENT)
        and month_of(row.at) == month
    )
    return int(sum(span.total_seconds() for span in spans))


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


def cost_per_valid_trial(ledger: Sequence[LedgerRow]) -> int | None:
    """Give the latest held-out run set's cost per priced valid trial, rounded up.

    A valid trial is a pass or a fail. A trial with no price is left out,
    so one run set with a few unpriced trials still gives an estimate. A
    run set whose priced valid trials all cost 0, such as one on the local
    model alone, is passed over too: a try may call a paid model, and an
    estimate of 0 would let it past the month's limit unchecked. None when
    no held-out run set has a valid trial that cost something.
    """
    for row in reversed(ledger):
        if (
            not isinstance(row, RunSetRow)
            or row.body.run_set.get("split") != "held_out"
        ):
            continue
        trials = cast(Sequence[Mapping[str, object]], row.body.run_set["trials"])
        costs = [
            cast(int, trial["micro_dollars"])
            for trial in trials
            if trial["outcome"] in ("pass", "fail")
            and trial["micro_dollars"] is not None
        ]
        if any(costs):
            return -(-sum(costs) // len(costs))
    return None


def trials_not_run(
    ledger: Sequence[LedgerRow], planned: Mapping[str, int], trials_per_task: int
) -> int:
    """Count the trials of the planned experiments' sides that have no run set yet.

    `planned` gives each experiment's number of tasks. A side counts whole
    until its run set row is written, so a side cut part way is counted as
    if none of it had run, and the estimate is never short.
    """
    done = {
        (row.experiment, row.body.side) for row in ledger if isinstance(row, RunSetRow)
    }
    return sum(
        tasks * trials_per_task
        for experiment, tasks in planned.items()
        for side in ("baseline", "candidate")
        if (experiment, side) not in done
    )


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

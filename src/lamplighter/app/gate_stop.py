"""One decision of `loop try`, read from the bench's ledger, and how it stops the try.

`loop try` stops on these rules as it runs, and `loop propose` reads them
again later, to tell the proposer how far an earlier candidate got. Both
read them here, so the two can never disagree.
"""

from collections.abc import Collection, Mapping, Sequence
from typing import Literal

from lamplighter.bench import GateDecision, RunSet, guard_down
from lamplighter.ports import (
    DecisionFacts,
    DecisionRow,
    GateSide,
    LedgerRow,
    PlanRow,
    RunSetRow,
    from_stored,
    screen_decision_fault,
)

# How a decision stopped a try, in the words the proposer is shown.
type GateStop = Literal["rejected", "guarded", "inconclusive"]


def gate_side(
    ledger: Sequence[LedgerRow],
    decision: DecisionRow,
    groups: Mapping[str, str],
    guard_groups: Collection[str],
) -> GateSide:
    """Give one side of the gate from its decision row in `ledger`.

    `groups` gives each task's group, and the guard is read on the tasks
    of `guard_groups`. The bench writes an experiment's plan and its two
    run sets before its decision, so they are in `ledger` too.
    """
    name = decision.experiment
    plan = next(r for r in ledger if isinstance(r, PlanRow) and r.experiment == name)
    sides = {
        r.body.side: from_stored(RunSet, r.body.run_set)
        for r in ledger
        if isinstance(r, RunSetRow) and r.experiment == name
    }
    decided = from_stored(GateDecision, decision.body.decision)
    down = guard_down(sides["baseline"], sides["candidate"], groups, guard_groups)
    return GateSide(
        row_id=decision.row_id,
        experiment=name,
        outcome=decided.outcome,
        config_ids=decision.config_ids,
        split=plan.body.split,
        code_revision=decision.code_revision,
        rule_hash=decided.rule_hash,
        guard_down=down,
    )


def gate_stop(side: GateSide, guard_margin: int) -> GateStop | None:
    """Say how a decision stops the try of a candidate, or None when it goes on.

    A reject stops it on either set, and so does a guard down by the
    margin or more. A dev set that is inconclusive goes on to the
    held-out set, which must keep.
    """
    if side.outcome == "reject":
        return "rejected"
    if side.guard_down >= guard_margin:
        return "guarded"
    if side.split == "held_out" and side.outcome != "keep":
        return "inconclusive"
    return None


def screen_stop(
    side: GateSide, facts: DecisionFacts, guard_margin: int
) -> GateStop | None:
    """Say how a decision stops the try of a change to the screen, or None.

    The screen's own rule says whether it stops: it needs no keep, only no
    worse. Its cost guard is part of the gate's decision, so a failed one
    is a reject.
    """
    if screen_decision_fault(side.split, side, facts, guard_margin) is None:
        return None
    if side.outcome == "inconclusive" and facts.why != "no_clear_difference":
        return "inconclusive"
    if side.outcome == "reject" or not facts.cost_guard_passed:
        return "rejected"
    return "guarded"

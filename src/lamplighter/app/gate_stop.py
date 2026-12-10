"""One decision of `loop try`, read from the bench's ledger, and how it stops the try.

`loop try` stops on these rules as it runs, and `loop propose` reads them
again later, to tell the proposer how far an earlier candidate got. Both
read them here, so the two can never disagree.
"""

from collections.abc import Collection, Mapping, Sequence
from typing import Literal

from lamplighter.bench import GateDecision, RunSet, guard_down
from lamplighter.ports import (
    CandidateBody,
    DecisionFacts,
    DecisionRow,
    DecisionWhy,
    GateSide,
    LedgerRow,
    PlanRow,
    RunSetRow,
    from_stored,
    screen_decision_fault,
)

# How a decision stopped a try, in the words the proposer is shown.
type GateStop = Literal["rejected", "guarded", "inconclusive"]
# Why a gate stopped before its test: it read neither the test nor a guard.
STOPPED_BEFORE_TEST = frozenset(
    {"budget_reached", "infra_over_limit", "task_without_valid_trial"}
)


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
    sides = _run_sets(ledger, name)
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


def _run_sets(ledger: Sequence[LedgerRow], name: str) -> dict[str, RunSet]:
    return {
        r.body.side: from_stored(RunSet, r.body.run_set)
        for r in ledger
        if isinstance(r, RunSetRow) and r.experiment == name
    }


def guard_skills(
    ledger: Sequence[LedgerRow],
    decision: DecisionRow,
    groups: Mapping[str, str],
    guard_groups: Collection[str],
) -> frozenset[str]:
    """Give the skills that a trial of a guard task loaded, on the candidate's side."""
    candidate = _run_sets(ledger, decision.experiment)["candidate"]
    return frozenset(
        skill
        for trial in candidate.trials
        if groups.get(trial.task) in guard_groups
        for skill in trial.skills_loaded
    )


def skill_of(body: CandidateBody) -> str | None:
    """Give the name of the skill a candidate changes, or None for another change."""
    return body.target if body.surface == "skill" else None


def unseen_stop(
    side: GateSide, skill: str | None, guard_skills: Collection[str]
) -> GateStop | None:
    """Say whether a keep of a skill on the held-out set stops, the guard blind to it.

    A skill acts only where the agent loads it, so the guard tasks show
    its harm only if one of them loaded it. A skill no guard task loaded
    is not kept, so the bench must hold guard tasks that look like the
    work it is for. Only the held-out set is asked, since the dev set may
    hold none of them; any other change acts on every run.
    """
    if skill is None or side.split != "held_out" or side.outcome != "keep":
        return None
    return None if skill in guard_skills else "guarded"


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


def guard_model_stop(
    side: GateSide, why: DecisionWhy, guard_margin: int
) -> GateStop | None:
    """Say how a guard experiment on one more model stops the try, or None.

    `why` is the reason of the experiment's decision. A guard experiment
    that stopped before its test cannot say the candidate is safe on that
    model, so it stops the try as inconclusive: it fails closed. One that
    found the candidate worse stops it, and so does a guard down by the
    margin or more, read pooled as on the other sets. It needs no keep:
    it asks only whether the candidate does harm there.
    """
    if why in STOPPED_BEFORE_TEST:
        return "inconclusive"
    if why == "worse" or side.guard_down >= guard_margin:
        return "guarded"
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

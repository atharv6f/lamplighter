"""How far an earlier candidate got, in the one word the proposer is shown.

The word is that of the candidate's latest step in either ledger: a
decision of `loop try`, in the bench's ledger, or a move of its rollout.
A decision that stopped the try gives the stop's word, and one that let
it go on gives "waiting", so a candidate tried again on new code takes
the word of its newest try. A decision is judged by the rollout rule and
the tasks' groups of the commit it was made at, as `loop try` judged it.
A try's guard experiments on other models are read between its dev and
held-out decisions, in the order `loop try` ran them; a try made before
they existed has none, and reads as it did.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.bench_settings import RolloutGuard, rollout_guard_at
from lamplighter.app.gate_screen import decision_facts, gate_screen
from lamplighter.app.gate_stop import (
    GateStop,
    gate_side,
    gate_stop,
    guard_model_stop,
    guard_skills,
    screen_stop,
    skill_of,
    unseen_stop,
)
from lamplighter.app.loop_parts import LoopParts
from lamplighter.app.loop_try import (
    changes_the_screen,
    experiment_names,
    is_guard_experiment,
)
from lamplighter.app.task_files import GATE, task_files_at
from lamplighter.app.task_set_view import task_set_view
from lamplighter.core import Reached
from lamplighter.ports import (
    CandidateBody,
    DecisionRow,
    Failure,
    GatePassedMove,
    GateSide,
    LedgerRow,
    MoveRow,
    OverrideRow,
    PlanRow,
    PromotedMove,
    RevertedMove,
    RolloutRow,
    WithdrawnMove,
    screen_run_fault,
)

SOURCE = "candidate_reached"
# One step of a candidate: the time its row was written, and the word it leaves.
type _Step = tuple[str, Reached]


@dataclass(frozen=True, slots=True)
class _GateRules:
    # What a decision of `loop try` was judged by: the rollout rule's guard
    # and each task's group.
    guard: RolloutGuard
    groups: Mapping[str, str]


async def candidate_reached(
    parts: LoopParts,
    rows: Sequence[RolloutRow],
    ledger: Sequence[LedgerRow],
    body: CandidateBody,
) -> Reached | Failure:
    """Say how far the candidate of `body` got, in one word.

    `rows` are the rollout ledger's and `ledger` the bench's. A candidate
    with no step yet, or whose latest step let it go on, is waiting. A
    failure is one of reading what a decision was judged by: the rule
    and the task set of its commit in the bench's checkout, and for a
    change to the screen the screen its trials ran.
    """
    gate = await _gate_steps(parts, rows, ledger, body)
    if isinstance(gate, Failure):
        return gate
    steps = [*gate, *_rollout_steps(rows, body.candidate)]
    steps.sort(key=lambda step: step[0])
    return steps[-1][1] if steps else "waiting"


def _rollout_steps(rows: Sequence[RolloutRow], candidate: str) -> list[_Step]:
    steps: list[_Step] = []
    for row in rows:
        word = _rollout_word(row, candidate)
        if word is not None:
            steps.append((row.at, word))
    return steps


def _rollout_word(row: RolloutRow, candidate: str) -> Reached | None:
    # A gate passed starts the rollout, so the candidate waits on it again
    # whatever an earlier try at other code said. The rollout's own stages
    # change nothing of that.
    if isinstance(row, OverrideRow):
        return "promoted" if row.body.candidate == candidate else None
    if not isinstance(row, MoveRow):
        return None
    move = row.body
    if isinstance(move, RevertedMove):
        return "reverted" if move.leaves == candidate else None
    if move.candidate != candidate:
        return None
    if isinstance(move, GatePassedMove):
        return "waiting"
    if isinstance(move, PromotedMove):
        return "promoted"
    if isinstance(move, WithdrawnMove):
        return "withdrawn"
    return None


async def _gate_steps(
    parts: LoopParts,
    rows: Sequence[RolloutRow],
    ledger: Sequence[LedgerRow],
    body: CandidateBody,
) -> list[_Step] | Failure:
    steps: list[_Step] = []
    for revision in _tried_at(rows, ledger, body.candidate):
        plan = _plan(ledger, experiment_names(body.candidate, revision)[0])
        rules = _rules_at(parts.bench.root, revision, plan.body.task_set_hash)
        if isinstance(rules, Failure):
            return rules
        step = await _try_step(parts, ledger, rules, body, revision)
        if isinstance(step, Failure):
            return step
        if step is not None:
            steps.append(step)
    return steps


def _tried_at(
    rows: Sequence[RolloutRow], ledger: Sequence[LedgerRow], candidate: str
) -> list[str]:
    # Each code revision at which a try of the candidate made a decision
    # and did not pass the gate, in order. A try that passed needs no
    # second look: its `gate_passed` move is later than its decisions,
    # and its rollout's moves say the rest.
    passed = {
        row.code_revision
        for row in rows
        if isinstance(row, MoveRow)
        and isinstance(row.body, GatePassedMove)
        and row.body.candidate == candidate
    }
    tried = (
        r.code_revision
        for r in ledger
        if isinstance(r, DecisionRow)
        and r.experiment in experiment_names(candidate, r.code_revision)
        and r.code_revision not in passed
    )
    return list(dict.fromkeys(tried))


def _rules_at(root: Path, revision: str, task_set_hash: str) -> _GateRules | Failure:
    # As the commit holds them, so a later change to the rule or the tasks
    # does not judge an old decision again.
    guard = rollout_guard_at(root, revision)
    if isinstance(guard, Failure):
        return guard
    files = task_files_at(root, GATE, revision)
    if isinstance(files, Failure):
        return files
    view = task_set_view(files, (), GATE)
    if view.hash != task_set_hash:
        # The files read are not the ones the try ran on, so their groups
        # cannot judge it.
        return Failure(
            kind="unavailable",
            effect="none",
            message=f"The task set of {revision} does not read as its try's did.",
            source=SOURCE,
        )
    return _GateRules(guard, view.groups)


def _plan(ledger: Sequence[LedgerRow], name: str) -> PlanRow:
    # A try's dev experiment is planned before any decision of the try.
    return next(r for r in ledger if isinstance(r, PlanRow) and r.experiment == name)


async def _try_step(
    parts: LoopParts,
    ledger: Sequence[LedgerRow],
    rules: _GateRules,
    body: CandidateBody,
    revision: str,
) -> _Step | Failure | None:
    # The try's latest decision, with the word it leaves: its stop, or
    # waiting when the try may go on. None when it has no decision.
    names = experiment_names(body.candidate, revision)
    step: _Step | None = None
    for name in _try_names(ledger, body.candidate, revision):
        decided = _decision(ledger, name)
        if decided is None:
            return step
        side = gate_side(ledger, decided, rules.groups, rules.guard.groups)
        seen = guard_skills(ledger, decided, rules.groups, rules.guard.groups)
        stop = _stop(ledger, body, side, rules.guard.margin) or unseen_stop(
            side, skill_of(body), seen
        )
        if stop is not None:
            return decided.at, stop
        step = (decided.at, "waiting")
    if step is None or not changes_the_screen(body):
        return step
    # Both decisions let a change to the screen pass, so the screen its
    # trials ran is judged too.
    screen = await gate_screen(
        parts.configs, parts.place, parts.bench.jobs, ledger, body.candidate, names
    )
    if isinstance(screen, Failure):
        return screen
    return step if screen_run_fault(screen) is None else (step[0], "rejected")


def _try_names(ledger: Sequence[LedgerRow], candidate: str, revision: str) -> list[str]:
    # The try's experiments in the order it runs them: dev, the guard on
    # each other model as they were planned, then held-out.
    dev, held_out = experiment_names(candidate, revision)
    guards = [
        r.experiment
        for r in ledger
        if isinstance(r, PlanRow)
        and is_guard_experiment(r.experiment, candidate, revision)
    ]
    return [dev, *guards, held_out]


def _decision(ledger: Sequence[LedgerRow], name: str) -> DecisionRow | None:
    return next(
        (r for r in ledger if isinstance(r, DecisionRow) and r.experiment == name),
        None,
    )


def _stop(
    ledger: Sequence[LedgerRow], body: CandidateBody, side: GateSide, margin: int
) -> GateStop | None:
    if changes_the_screen(body):
        return screen_stop(side, decision_facts(ledger, side.experiment), margin)
    if side.split == "guard":
        why = decision_facts(ledger, side.experiment).why
        return guard_model_stop(side, why, margin)
    return gate_stop(side, margin)

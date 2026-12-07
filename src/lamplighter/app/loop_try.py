"""`loop try`: a candidate through the gate, on the dev set and then the held-out set.

A try can be started again after any interruption. It plans an
experiment only when the bench ledger has no plan of that name, and
`bench run` carries a planned experiment on from where it stopped. The
experiments are named by the candidate and the code revision, so a try
on new code makes new experiments and never reads the old decisions.

The limits on spend and on the held-out set are checked before each
experiment that has no decision yet, so a try whose dev experiment ran
for hours is checked again before it uses the held-out set. Two tries
started within the same minutes can still both pass a check: nothing
holds the bench between a check and the start row it allows.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.bench_commands import plan_experiment
from lamplighter.app.bench_parts import revision_fault, task_view
from lamplighter.app.bench_run import run_experiment
from lamplighter.app.bench_settings import ROLLOUT_RULE, read_rollout_rule
from lamplighter.app.gate_screen import (
    decision_facts,
    gate_screen,
    untested_screen_fault,
)
from lamplighter.app.gate_stop import (
    GateStop,
    gate_side,
    gate_stop,
    guard_skills,
    skill_of,
    unseen_stop,
)
from lamplighter.app.loop_parts import LoopParts
from lamplighter.app.loop_settings import (
    MICRO_DOLLARS,
    LoopSettings,
    read_loop_settings,
)
from lamplighter.app.service_revision import service_revision
from lamplighter.app.stored_configs import LEAST_PREFIX
from lamplighter.app.task_files import GATE
from lamplighter.core import (
    LOOP_EXPERIMENT,
    RolloutRule,
    cost_per_valid_trial,
    held_out_counts,
    month_of,
    month_spend,
    room,
    trials_not_run,
)
from lamplighter.ports import (
    GATE_PASS_VERSION,
    Approval,
    CandidateBody,
    CandidateRow,
    DecisionRow,
    Failure,
    GatePassedMove,
    GateScreen,
    GateSide,
    LedgerRow,
    MoveRow,
    PlanRow,
    RolloutRow,
    RolloutState,
    SplitName,
    StartRow,
    TagRow,
    rollout_state,
    screen_decision_fault,
    screen_gate_fault,
    utc_text,
)

# The fewest held-out tasks below full passes with which a keep can happen.
ROOM_NEEDED = 4
AT_SERVICE_REVISION = "The bench must run at the service's code revision."
# An agent's skill is made with no type. The gate reads none, but it
# takes a skill only once you have named the failures it is for, as every
# other candidate was made for its type.
UNTYPED = "Give it a type that has bench tasks first, or promote it with --unmeasured."
# How much of an id a message shows, as `loop failures` shows it.
SHOWN = 12
# How much of the code revision an experiment's name holds.
_REVISION_CHARS = 8


@dataclass(frozen=True, slots=True)
class _Read:
    # What the refusals and the experiments are worked out from.
    rows: Sequence[RolloutRow]
    ledger: Sequence[LedgerRow]
    rule: RolloutRule
    settings: LoopSettings
    groups: Mapping[str, str]
    dev_tasks: int
    held_out_tasks: int
    task_set_hash: str
    trials_per_task: int
    month: str


@dataclass(frozen=True, slots=True)
class _Try:
    # The candidate on its way, the config it is measured against, the
    # names of its two experiments, whether it changes the screen, whose
    # pass is judged by the screen's own rule, and the skill it changes.
    candidate: str
    active: str
    revision: str
    rule: RolloutRule
    groups: Mapping[str, str]
    dev: str
    held_out: str
    changes_screen: bool
    skill: str | None


async def try_candidate(parts: LoopParts, named: str) -> int:
    """Put a candidate through the gate on the dev set, then on the held-out set.

    `named` is the candidate's id, or a start of it of at least 8
    characters. It refuses, writing nothing, when the candidate cannot be
    tried now, and before the held-out experiment when the limits no
    longer let it use the held-out set. On a keep of the held-out set
    that the guard lets through on both sets, it appends the
    `gate_passed` move, and the rollout starts. A reject, an inconclusive
    held-out set, or the guard stops it with the outcome said: the command
    did its job, so the exit code is 0. A change to `[screen]` is judged
    by the screen's rule instead, which needs no keep, and a screen turned
    on is refused before it spends unless its test chose it.
    """
    revision = parts.bench.revision()
    chosen = await _chosen(parts, named, revision)
    if isinstance(chosen, str):
        return parts.refuse(chosen)
    dev = await _step(parts, chosen, chosen.dev, "dev")
    if isinstance(dev, int):
        return dev
    if chosen.changes_screen:
        return await _screen_try(parts, chosen, dev)
    # The guard is read on both sets, so a dev set that lost guarded
    # passes stops before the held-out set is used up on it.
    stop = gate_stop(dev, chosen.rule.guard_margin)
    if stop is not None:
        return _stopped(parts, chosen, dev, stop)
    held_out = await _step(parts, chosen, chosen.held_out, "held_out")
    if isinstance(held_out, int):
        return held_out
    stop = gate_stop(held_out, chosen.rule.guard_margin)
    if stop is not None:
        return _stopped(parts, chosen, held_out, stop)
    ledger = await parts.bench.ledger.rows()
    if isinstance(ledger, Failure):
        return parts.refuse(ledger.message)
    decision = _decision(ledger, chosen.held_out)
    seen = guard_skills(ledger, decision, chosen.groups, chosen.rule.guard_groups)
    if unseen_stop(held_out, chosen.skill, seen) is not None:
        return _unseen(parts, chosen)
    return await _passed(parts, chosen, _gate_body(chosen, dev, held_out, None))


async def _screen_try(parts: LoopParts, chosen: _Try, dev: GateSide) -> int:
    # The dev decision is judged first, so a dev set that did not finish,
    # or came out worse, does not use up the held-out set.
    ledger = await parts.bench.ledger.rows()
    if isinstance(ledger, Failure):
        return parts.refuse(ledger.message)
    facts = decision_facts(ledger, chosen.dev)
    fault = screen_decision_fault("dev", dev, facts, chosen.rule.guard_margin)
    if fault is not None:
        return _not_passed(parts, chosen, fault)
    held_out = await _step(parts, chosen, chosen.held_out, "held_out")
    if isinstance(held_out, int):
        return held_out
    ledger = await parts.bench.ledger.rows()
    if isinstance(ledger, Failure):
        return parts.refuse(ledger.message)
    screen = await gate_screen(
        parts.configs,
        parts.place,
        parts.bench.jobs,
        ledger,
        chosen.candidate,
        (chosen.dev, chosen.held_out),
    )
    if isinstance(screen, Failure):
        return parts.refuse(screen.message)
    body = _gate_body(chosen, dev, held_out, screen)
    fault = screen_gate_fault(body, screen)
    if fault is not None:
        return _not_passed(parts, chosen, fault)
    return await _passed(parts, chosen, body)


def experiment_names(candidate: str, revision: str) -> tuple[str, str]:
    """Give the names of a candidate's dev and held-out experiments at a revision."""
    stem = f"{LOOP_EXPERIMENT}{candidate[:SHOWN]}-{revision[:_REVISION_CHARS]}"
    return f"{stem}-dev", f"{stem}-held"


async def _chosen(parts: LoopParts, named: str, revision: str) -> _Try | str:
    # In the order of the refusals of `loop try`.
    read = await _read(parts)
    if isinstance(read, str):
        return read
    found = named_candidate(read.rows, named)
    if isinstance(found, str):
        return found
    candidate = found.body.candidate
    state = rollout_state(read.rows)
    refused = _rollout_fault(read.rows, state, found, revision)
    if refused is not None:
        return refused
    refused = service_revision_fault(parts, revision)
    if refused is not None:
        return refused
    # After the refusals a type cannot cure, so a retype is never in vain.
    if candidate_type(read.rows, found) is None:
        return UNTYPED
    dev, held_out = experiment_names(candidate, revision)
    active = found.body.parent
    changes_screen = changes_the_screen(found.body)
    if changes_screen:
        # Before any trial is paid for: no trial can make up for the test.
        untested = await untested_screen_fault(
            parts.configs, parts.place, read.ledger, candidate
        )
        if untested is not None:
            return untested
    return _Try(
        candidate,
        active,
        revision,
        read.rule,
        read.groups,
        dev,
        held_out,
        changes_screen,
        skill_of(found.body),
    )


async def _step(
    parts: LoopParts, chosen: _Try, name: str, split: SplitName
) -> GateSide | int:
    # The limits come first, unless the experiment is decided already: a
    # try carried on after it stopped then only says its outcome again.
    # A changed checkout is refused by `bench plan` and `bench run`
    # themselves, before they write a row.
    read = await _read(parts)
    if isinstance(read, str):
        return parts.refuse(read)
    if not any(
        isinstance(r, DecisionRow) and r.experiment == name for r in read.ledger
    ):
        refused = _spend_fault(read, chosen.dev, chosen.held_out) or _held_out_fault(
            read, chosen
        )
        if refused is not None:
            return parts.refuse(refused)
    return await _through(parts, chosen, name, split)


async def _read(parts: LoopParts) -> _Read | str:
    rows = await parts.rollout.rows()
    if isinstance(rows, Failure):
        return rows.message
    ledger = await parts.bench.ledger.rows()
    if isinstance(ledger, Failure):
        return ledger.message
    rule = read_rollout_rule(parts.bench.root / ROLLOUT_RULE)
    if isinstance(rule, Failure):
        return rule.message
    settings = read_loop_settings(parts.settings_file)
    if isinstance(settings, str):
        return settings
    gate = parts.bench.rule()
    if isinstance(gate, Failure):
        return gate.message
    view = task_view(parts.bench.root, GATE)
    if isinstance(view, Failure):
        return view.message
    if view.faults or view.split is None:
        return view.faults[0]
    return _Read(
        rows=rows,
        ledger=ledger,
        rule=rule,
        settings=settings,
        groups=view.groups,
        dev_tasks=len(view.split.dev),
        held_out_tasks=len(view.split.held_out),
        task_set_hash=view.hash,
        trials_per_task=gate.trials_per_task,
        month=month_of(utc_text(parts.clock.now())),
    )


def changes_the_screen(body: CandidateBody) -> bool:
    """Say whether the candidate changes `[screen]`, whose pass has its own rule."""
    return body.surface == "settings" and body.target == "screen"


def candidate_type(rows: Sequence[RolloutRow], found: CandidateRow) -> str | None:
    """Give a candidate's failure type: its latest tag's, or else its own.

    None for an agent's skill that was never given one.
    """
    tags = [
        row.body.failure_type
        for row in rows
        if isinstance(row, TagRow) and row.body.candidate == found.body.candidate
    ]
    return tags[-1] if tags else found.body.failure_type


def named_candidate(rows: Sequence[RolloutRow], named: str) -> CandidateRow | str:
    """Give the candidate row `named` names, or why there is not one.

    `named` is a start of the candidate's id of at least `LEAST_PREFIX`
    characters, which no other candidate's id starts with.
    """
    found = [
        row
        for row in rows
        if isinstance(row, CandidateRow)
        and len(named) >= LEAST_PREFIX
        and row.body.candidate.startswith(named)
    ]
    if len(found) > 1:
        return f"{named} names more than one candidate. Give more of its id."
    return found[0] if found else f"No candidate {named}."


def _rollout_fault(
    rows: Sequence[RolloutRow], state: RolloutState, found: CandidateRow, revision: str
) -> str | None:
    candidate = found.body.candidate
    if found.body.parent != state.active:
        return (
            f"{candidate[:SHOWN]} was made from another config."
            " Propose it again from the one in use."
        )
    if state.rollout is not None:
        return (
            f"Candidate {state.rollout.candidate[:SHOWN]} is in rollout."
            " Withdraw it first."
        )
    if any(_gate_passed(row, candidate, revision) for row in rows):
        return (
            f"{candidate[:SHOWN]} went through the gate at this code revision"
            " already. A second look on the same held-out set is not allowed."
        )
    return None


def service_revision_fault(parts: LoopParts, revision: str) -> str | None:
    """Say why the gate cannot run at the checkout's `revision`, or None.

    The checkout must be clean, as every experiment's must, and at the
    code the service last started on: the service withdraws a candidate
    whose gate was at other code, so a try at another revision would be
    paid for and then thrown away.
    """
    unusable = revision_fault(revision, clean=True)
    if unusable is not None:
        return unusable
    running = service_revision(Path(parts.place.store.dir))
    if isinstance(running, Failure):
        return running.message
    if running is None:
        return (
            "The service has not started on this store, so its code revision is"
            " not known. Start it, then try again."
        )
    if running != revision:
        return (
            f"{AT_SERVICE_REVISION} This checkout is at {revision[:SHOWN]}, and"
            f" the service at {running[:SHOWN]}."
        )
    return None


def _gate_passed(row: RolloutRow, candidate: str, revision: str) -> bool:
    return (
        isinstance(row, MoveRow)
        and isinstance(row.body, GatePassedMove)
        and row.body.candidate == candidate
        and row.code_revision == revision
    )


def _spend_fault(read: _Read, dev: str, held_out: str) -> str | None:
    planned = {dev: read.dev_tasks, held_out: read.held_out_tasks}
    left = trials_not_run(read.ledger, planned, read.trials_per_task)
    per_trial = cost_per_valid_trial(read.ledger)
    if left and per_trial is None:
        return (
            "No held-out run set has a priced trial, so the cost of the try"
            " cannot be estimated. Run one held-out experiment with"
            " lamplighter bench plan and bench run first."
        )
    estimate = left * (per_trial or 0)
    spent = month_spend(read.ledger, read.rows, read.month)
    most = read.settings.month_dollars
    # A try with nothing left to run spends nothing, so it takes the loop
    # past no limit, and it may be carried on to its row.
    if not left or spent + estimate <= most * MICRO_DOLLARS:
        return None
    return (
        f"This would take the loop past ${most} this month:"
        f" {_dollars(spent)} spent, and about {_dollars(estimate)} for the"
        f" {left} trials still to run."
    )


def _held_out_fault(read: _Read, chosen: _Try) -> str | None:
    held_out = chosen.held_out
    if any(isinstance(r, StartRow) and r.experiment == held_out for r in read.ledger):
        # This try's held-out experiment has started, so its use is
        # counted already, and carrying it on uses the set no more.
        return None
    uses = held_out_counts(read.ledger, read.month, read.rule.refresh_new_tasks)
    if uses.this_month >= read.settings.held_out_uses_per_month:
        return f"The held-out set has been used {uses.this_month} times this month."
    if uses.since_refresh >= read.rule.held_out_uses_per_refresh:
        return (
            f"The held-out set needs at least {read.rule.refresh_new_tasks}"
            " new tasks first."
        )
    if chosen.changes_screen:
        # The screen's rule needs no keep, so no room to improve either.
        return None
    left = room(read.ledger, chosen.active, read.task_set_hash)
    if left is not None and left < ROOM_NEEDED:
        return (
            f"Only {left} held-out tasks have room to improve, so the gate"
            " cannot keep. Add tasks first."
        )
    return None


async def _through(
    parts: LoopParts, chosen: _Try, name: str, split: SplitName
) -> GateSide | int:
    # Plan the experiment unless it is planned, then run it, or carry it
    # on, to its decision. Either command prints its own lines.
    ledger = await parts.bench.ledger.rows()
    if isinstance(ledger, Failure):
        return parts.refuse(ledger.message)
    if not any(isinstance(r, PlanRow) and r.experiment == name for r in ledger):
        sides = (chosen.active, chosen.candidate)
        note = f"loop try of {chosen.candidate[:SHOWN]}"
        settings = parts.settings_file
        code = await plan_experiment(parts.bench, name, settings, sides, split, note)
        if code != 0:
            return code
    code = await run_experiment(parts.bench, name, parts.settings_file)
    if code != 0:
        return code
    ledger = await parts.bench.ledger.rows()
    if isinstance(ledger, Failure):
        return parts.refuse(ledger.message)
    return _gate_side(ledger, chosen, name)


def _gate_side(ledger: Sequence[LedgerRow], chosen: _Try, name: str) -> GateSide:
    decision = _decision(ledger, name)
    return gate_side(ledger, decision, chosen.groups, chosen.rule.guard_groups)


def _decision(ledger: Sequence[LedgerRow], name: str) -> DecisionRow:
    # `bench run` ended well, so the experiment's decision is in the ledger.
    return next(
        r for r in ledger if isinstance(r, DecisionRow) and r.experiment == name
    )


def _stopped(parts: LoopParts, chosen: _Try, side: GateSide, stop: GateStop) -> int:
    candidate = chosen.candidate[:SHOWN]
    where = "dev" if side.split == "dev" else "held-out"
    if stop == "rejected":
        said = f"The gate rejected candidate {candidate} on the {where} set."
    elif stop == "guarded":
        groups = _listed(chosen.rule.guard_groups, "and")
        said = (
            f"The guard stopped candidate {candidate} on the {where} set: it"
            f" lost {side.guard_down} passes on the {groups} tasks, and"
            f" {chosen.rule.guard_margin} stop it."
        )
    else:
        said = (
            f"The gate's decision on the {where} set is {side.outcome},"
            f" so candidate {candidate} was not kept."
        )
    print(f"{said} It goes no further.", file=parts.out)
    return 0


def _unseen(parts: LoopParts, chosen: _Try) -> int:
    groups = _listed(chosen.rule.guard_groups, "or")
    print(
        f"The guard never saw the skill {chosen.skill} of candidate"
        f" {chosen.candidate[:SHOWN]} at work: no {groups} task on the held-out"
        " set loaded it, so the gate cannot tell whether it does harm. It goes"
        " no further.",
        file=parts.out,
    )
    return 0


def _listed(names: Sequence[str], last_word: str) -> str:
    # "a", "a and b", "a, b and c".
    if len(names) < 2:
        return "".join(names)
    return f"{', '.join(names[:-1])} {last_word} {names[-1]}"


def _not_passed(parts: LoopParts, chosen: _Try, fault: str) -> int:
    print(
        f"The gate did not pass candidate {chosen.candidate[:SHOWN]}: {fault}"
        " It goes no further.",
        file=parts.out,
    )
    return 0


def _gate_body(
    chosen: _Try, dev: GateSide, held_out: GateSide, screen: GateScreen | None
) -> GatePassedMove:
    return GatePassedMove(
        stage="gate_passed",
        candidate=chosen.candidate,
        # You typed the command, so you approve the move it writes.
        approved_by=Approval(kind="you", rule=None),
        dev=dev,
        held_out=held_out,
        guard_margin=chosen.rule.guard_margin,
        screen=screen,
    )


async def _passed(parts: LoopParts, chosen: _Try, body: GatePassedMove) -> int:
    row = MoveRow(
        kind="move",
        row_id=parts.ids.new_id(),
        at=utc_text(parts.clock.now()),
        by="command",
        code_revision=chosen.revision,
        body=body,
        v=GATE_PASS_VERSION,
    )
    failed = await parts.rollout.append(row)
    if failed is not None:
        return parts.refuse(failed.message)
    print(
        f"Candidate {chosen.candidate[:SHOWN]} passed the gate on both sets."
        " Its rollout starts with a shadow of your jobs.",
        file=parts.out,
    )
    return 0


def _dollars(micro_dollars: int) -> str:
    return f"${micro_dollars / MICRO_DOLLARS:,.2f}"

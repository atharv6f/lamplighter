"""`loop try`: a candidate through the gate, on the dev set and then the held-out set.

Between the two, the guard's tasks run once more on each other model the
config can route a run to, with both sides sent to that model alone, so
a change that does harm only on a weaker model stops before it uses the
held-out set.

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

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.bench_commands import (
    GateSplit,
    guard_tasks,
    plan_experiment,
    plan_guard_experiment,
)
from lamplighter.app.bench_parts import revision_fault, task_view
from lamplighter.app.bench_run import run_experiment
from lamplighter.app.bench_settings import ROLLOUT_RULE, read_rollout_rule
from lamplighter.app.gate_screen import (
    decision_facts,
    gate_screen,
    untested_screen_fault,
)
from lamplighter.app.gate_stop import (
    STOPPED_BEFORE_TEST,
    GateStop,
    gate_side,
    gate_stop,
    guard_model_stop,
    guard_skills,
    skill_of,
    unseen_stop,
)
from lamplighter.app.guard_models import guard_models, is_paid, routed_copy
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
    month_machine_seconds,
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
    DecisionWhy,
    Failure,
    GatePassedMove,
    GateScreen,
    GateSide,
    JsonObject,
    LedgerRow,
    MoveRow,
    PlanRow,
    RolloutRow,
    RolloutState,
    StartRow,
    TagRow,
    rollout_state,
    screen_decision_fault,
    screen_gate_fault,
    utc_text,
    withdrawn_untried,
)

# The fewest held-out tasks below full passes with which a keep can happen.
ROOM_NEEDED = 4
AT_SERVICE_REVISION = "The bench must run at the service's code revision."
# An agent's skill is made with no type. The gate reads none, but it
# takes a skill only once you have named the failures it is for, as every
# other candidate was made for its type.
UNTYPED = "Give it a type that has bench tasks first, or promote it with --unmeasured."
# An hour, in the seconds the bench's run sets give.
_HOUR_SECONDS = 3600
# How much of an id a message shows, as `loop failures` shows it.
SHOWN = 12
# What a try says when you asked it to stop, before its next experiment.
STOPPED = (
    "The try stopped as you asked. The experiments that ran are kept, and"
    " trying it again carries on from them."
)
# How much of the code revision an experiment's name holds.
_REVISION_CHARS = 8
# What a guard experiment's name holds after its try's stem, and then its
# model's place in the sorted list: a model's own name could pass the
# longest name the bench takes.
_GUARD = "-guard"

# Writes the plan of one experiment of a try, and gives its exit code.
type _Plan = Callable[[], Awaitable[int]]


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
    guard_tasks: int
    task_set_hash: str
    trials_per_task: int
    month: str


@dataclass(frozen=True, slots=True)
class _Guard:
    # One more model the guard asks: the experiment's name, the two sides'
    # copies routed to the model, and whether its runs cost money.
    model: str
    name: str
    baseline: str
    candidate: str
    paid: bool


@dataclass(frozen=True, slots=True)
class _Try:
    # The candidate on its way, the config it is measured against, the
    # names of its two experiments, whether it changes the screen, whose
    # pass is judged by the screen's own rule, the skill it changes, and
    # the guard's experiments on the other models.
    candidate: str
    active: str
    revision: str
    rule: RolloutRule
    groups: Mapping[str, str]
    dev: str
    held_out: str
    changes_screen: bool
    skill: str | None
    guards: tuple[_Guard, ...]


async def try_candidate(parts: LoopParts, named: str) -> int:
    """Put a candidate through the gate on the dev set, then on the held-out set.

    `named` is the candidate's id, or a start of it of at least 8
    characters. Between the two sets, the guard's tasks run on each other
    model the configs route a run to, with both sides' copies routed to
    it alone. It refuses when the candidate cannot be tried now, writing
    nothing but those copies to the config store, and before each later
    experiment when the limits no longer let it run. On a keep of the
    held-out set that the guard lets through on both sets and on every
    other model, it appends the `gate_passed` move, and the rollout
    starts. A reject, an inconclusive held-out set, or the guard stops it
    with the outcome said: the command did its job, so the exit code is
    0. A change to `[screen]` is judged by the screen's rule instead,
    which needs no keep and no other model, and a screen turned on is
    refused before it spends unless its test chose it.
    """
    revision = parts.bench.revision()
    chosen = await _chosen(parts, named, revision)
    if isinstance(chosen, str):
        return parts.refuse(chosen)
    dev = await _step(parts, chosen, chosen.dev, _main_plan(parts, chosen, "dev"))
    if isinstance(dev, int):
        return dev
    if chosen.changes_screen:
        return await _screen_try(parts, chosen, dev)
    code = await _before_held_out(parts, chosen, dev)
    if code is not None:
        return code
    held_out = await _held_out_step(parts, chosen)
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
    held_out = await _held_out_step(parts, chosen)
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


async def _before_held_out(parts: LoopParts, chosen: _Try, dev: GateSide) -> int | None:
    # The guard is read on the dev set and then on each other model, so a
    # candidate that does harm stops before the held-out set is used up on
    # it. The exit code when the try stops, or None when it goes on.
    stop = gate_stop(dev, chosen.rule.guard_margin)
    if stop is not None:
        return _stopped(parts, chosen, dev, stop)
    for guard in chosen.guards:
        code = await _guard_try(parts, chosen, guard)
        if code is not None:
            return code
    return None


async def _guard_try(parts: LoopParts, chosen: _Try, guard: _Guard) -> int | None:
    # One guard experiment to its decision: the exit code when it stops
    # the try, or None when the try goes on.
    side = await _step(parts, chosen, guard.name, _guard_plan(parts, chosen, guard))
    if isinstance(side, int):
        return side
    ledger = await parts.bench.ledger.rows()
    if isinstance(ledger, Failure):
        return parts.refuse(ledger.message)
    why = decision_facts(ledger, guard.name).why
    stop = guard_model_stop(side, why, chosen.rule.guard_margin)
    if stop is None:
        return None
    return _guard_stopped(parts, chosen, guard.model, side, why)


async def _held_out_step(parts: LoopParts, chosen: _Try) -> GateSide | int:
    plan = _main_plan(parts, chosen, "held_out")
    return await _step(parts, chosen, chosen.held_out, plan)


def experiment_names(candidate: str, revision: str) -> tuple[str, str]:
    """Give the names of a candidate's dev and held-out experiments at a revision."""
    stem = _stem(candidate, revision)
    return f"{stem}-dev", f"{stem}-held"


def guard_experiment_name(candidate: str, revision: str, place: int) -> str:
    """Give the name of a try's guard experiment on the model at `place`, from 1."""
    return f"{_stem(candidate, revision)}{_GUARD}{place}"


def is_guard_experiment(name: str, candidate: str, revision: str) -> bool:
    """Say whether `name` is one of the guard experiments of a try at a revision."""
    start = f"{_stem(candidate, revision)}{_GUARD}"
    return name.startswith(start) and name[len(start) :].isdigit()


def _stem(candidate: str, revision: str) -> str:
    return f"{LOOP_EXPERIMENT}{candidate[:SHOWN]}-{revision[:_REVISION_CHARS]}"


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
    guards: tuple[_Guard, ...] = ()
    if changes_screen:
        # Before any trial is paid for: no trial can make up for the test.
        untested = await untested_screen_fault(
            parts.configs, parts.place, read.ledger, candidate
        )
        if untested is not None:
            return untested
    else:
        # The screen changes which messages are screened, not what the
        # agent reads, so a change to it is asked on no other model.
        made = await _guards(parts, active, candidate, revision)
        if isinstance(made, str):
            return made
        guards = made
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
        guards,
    )


async def _guards(
    parts: LoopParts, active: str, candidate: str, revision: str
) -> tuple[_Guard, ...] | str:
    # Each side's copy is put in the store, which writes nothing for a
    # record it holds, so a try carried on after a kill plans on the same
    # ids. A copy the store refuses stops the try before it spends: the
    # guard cannot be skipped on a model it cannot ask.
    records: list[JsonObject] = []
    for config_id in (active, candidate):
        record = await parts.configs.get(config_id)
        if isinstance(record, Failure):
            return record.message
        records.append(record)
    baseline, cand = records
    guards: list[_Guard] = []
    for place, model in enumerate(guard_models(baseline, cand), start=1):
        ids: list[str] = []
        for record in (baseline, cand):
            put = await parts.configs.put(routed_copy(record, model))
            if isinstance(put, Failure):
                return f"The guard cannot run on {model}: {put.message}"
            ids.append(put)
        name = guard_experiment_name(candidate, revision, place)
        paid = is_paid(baseline, model) or is_paid(cand, model)
        guards.append(_Guard(model, name, ids[0], ids[1], paid))
    return tuple(guards)


def _main_plan(parts: LoopParts, chosen: _Try, split: GateSplit) -> _Plan:
    name = chosen.dev if split == "dev" else chosen.held_out
    sides = (chosen.active, chosen.candidate)
    note = f"loop try of {chosen.candidate[:SHOWN]}"
    return lambda: plan_experiment(
        parts.bench, name, parts.settings_file, sides, split, note
    )


def _guard_plan(parts: LoopParts, chosen: _Try, guard: _Guard) -> _Plan:
    sides = (guard.baseline, guard.candidate)
    note = f"loop try of {chosen.candidate[:SHOWN]}, the guard on {guard.model}"
    groups = chosen.rule.guard_groups
    return lambda: plan_guard_experiment(
        parts.bench, guard.name, parts.settings_file, sides, groups, note
    )


async def _step(
    parts: LoopParts, chosen: _Try, name: str, plan: _Plan
) -> GateSide | int:
    # The limits come first, unless the experiment is decided already: a
    # try carried on after it stopped then only says its outcome again.
    # A changed checkout is refused by `bench plan` and `bench run`
    # themselves, before they write a row.
    if parts.stop_asked():
        return parts.refuse(STOPPED)
    read = await _read(parts)
    if isinstance(read, str):
        return parts.refuse(read)
    if withdrawn_untried(read.rows, chosen.candidate):
        return parts.refuse(_withdrawn(chosen.candidate))
    if not any(
        isinstance(r, DecisionRow) and r.experiment == name for r in read.ledger
    ):
        refused = (
            _spend_fault(read, chosen)
            or _machine_fault(read)
            or _held_out_fault(read, chosen)
        )
        if refused is not None:
            return parts.refuse(refused)
    return await _through(parts, chosen, name, plan)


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
    guarded = guard_tasks(view.split, view.groups, rule.guard_groups)
    return _Read(
        rows=rows,
        ledger=ledger,
        rule=rule,
        settings=settings,
        groups=view.groups,
        dev_tasks=len(view.split.dev),
        held_out_tasks=len(view.split.held_out),
        guard_tasks=len(guarded),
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


def _withdrawn(candidate: str) -> str:
    return f"Candidate {candidate[:SHOWN]} was withdrawn, so it is not tried."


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
    if withdrawn_untried(rows, candidate):
        return _withdrawn(candidate)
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


def _spend_fault(read: _Read, chosen: _Try) -> str | None:
    # A guard experiment on a model on this Mac costs nothing, so its trials
    # add nothing to the estimate.
    planned = {chosen.dev: read.dev_tasks, chosen.held_out: read.held_out_tasks}
    planned |= {g.name: read.guard_tasks for g in chosen.guards if g.paid}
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


def _machine_fault(read: _Read) -> str | None:
    # No estimate of an experiment's time is made: a try stops before the
    # next experiment once the month's time is used up.
    hours = read.settings.machine_hours
    if hours is None:
        return None
    used = month_machine_seconds(read.ledger, read.month)
    if used < hours * _HOUR_SECONDS:
        return None
    limit = "1 hour" if hours == 1 else f"{hours} hours"
    return (
        f"The loop's experiments have used this month's machine time, {limit}"
        " (loop.machine_hours)."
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
    parts: LoopParts, chosen: _Try, name: str, plan: _Plan
) -> GateSide | int:
    # Plan the experiment unless it is planned, then run it, or carry it
    # on, to its decision. Either command prints its own lines.
    ledger = await parts.bench.ledger.rows()
    if isinstance(ledger, Failure):
        return parts.refuse(ledger.message)
    if not any(isinstance(r, PlanRow) and r.experiment == name for r in ledger):
        code = await plan()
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


def _guard_stopped(
    parts: LoopParts, chosen: _Try, model: str, side: GateSide, why: DecisionWhy
) -> int:
    candidate = chosen.candidate[:SHOWN]
    groups = _listed(chosen.rule.guard_groups, "and")
    if why in STOPPED_BEFORE_TEST:
        said = (
            f"The guard could not decide on {model}, so it cannot say candidate"
            f" {candidate} does no harm there."
        )
    elif side.guard_down < chosen.rule.guard_margin:
        said = (
            f"The guard found candidate {candidate} worse on the {groups} tasks"
            f" on {model}."
        )
    else:
        said = (
            f"The guard stopped candidate {candidate} on {model}: it lost"
            f" {side.guard_down} passes on the {groups} tasks there, and"
            f" {chosen.rule.guard_margin} stop it."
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

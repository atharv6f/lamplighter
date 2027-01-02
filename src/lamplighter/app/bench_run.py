"""`bench run`: an experiment's two run sets and its decision, or a loose run set.

An experiment can be started again after any interruption. For each side
it skips the side whose run set is in the ledger, carries on the job of a
side whose `start` row is there, or writes the `start` row and only then
starts the job. So no trial of a side exists without its `start` row.

A side is a settings file, or a stored config that runs where the settings
file of `bench run` says. A plan names a stored config by its file, which
ends `.json`, and a settings file never does: `bench plan` refuses one.

A side whose `[screen]` is on runs while its screen is served on that
side's own port, and a loose run set of the harness on the baseline's.
"""

import dataclasses
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from lamplighter.app.bench_lines import decision_lines, noise_floor_line, run_set_line
from lamplighter.app.bench_parts import (
    AS_ROOT,
    CHANGED_DURING,
    HELD_OUT,
    NO_KEY,
    NOT_CAPPED,
    BenchParts,
    LoadedSettings,
    ledger_rows,
    loaded,
    loaded_stored,
    revision_fault,
    task_view,
)
from lamplighter.app.config import Config
from lamplighter.app.secrets import ENV_KEY, KEY_NAME, key_refusal
from lamplighter.app.task_files import GATE, TaskSet
from lamplighter.bench import (
    HARNESS,
    ConfigLadder,
    ConfigModel,
    GateDecision,
    NotWhole,
    RunSet,
    RunSetPlan,
    compare,
    gate_rule,
    rule_hash,
    run_set,
)
from lamplighter.core import (
    BASELINE_BENCH_PORT,
    CANDIDATE_BENCH_PORT,
    ScreenSettings,
    route_for,
)
from lamplighter.ports import (
    DecisionBody,
    DecisionRow,
    Failure,
    HarnessAgentSpec,
    Job,
    JsonObject,
    LedgerRow,
    PlanRow,
    RunnerAgentSpec,
    RunSetBody,
    RunSetRow,
    RunSetSide,
    Side,
    StartBody,
    StartRow,
    TrialFacts,
    from_stored,
    held_out_uses,
    to_plain,
    utc_text,
)

# The ending of a stored config's file, as the file store names it. A plan
# names the file itself, since a side's copy is of its bytes.
STORED_ENDING = ".json"
SETTINGS_COPY = "settings.toml"
CONFIG_COPY = "config.json"
STALE_PLAN = "The plan was made for other tasks, code or rule. Plan a new experiment."
CAPPED = "LAMPLIGHTER_BENCH_KEY_IS_CAPPED"
# Harbor's own agents, each with the options of the bench's baselines.
BASELINES: dict[str, JsonObject] = {
    "terminus-2": {"max_turns": 40},
    "claude-code": {
        "version": "2.1.326",
        "max_turns": 40,
        "max_budget_usd": "1",
        "disable_web_search": True,
    },
}
_SIDES: tuple[Side, ...] = ("baseline", "candidate")
# Each side's screen has a port of its own, so a side's trials find its
# adapter there whatever the service serves.
_SCREEN_PORTS: dict[Side, int] = {
    "baseline": BASELINE_BENCH_PORT,
    "candidate": CANDIDATE_BENCH_PORT,
}


@dataclass(frozen=True, slots=True)
class _Chosen:
    task_set: TaskSet
    tasks: tuple[str, ...]
    task_set_hash: str
    trials_per_task: int
    # What the run set row names its tasks by: the side of the gate's
    # split, or the tier.
    split: str


@dataclass(frozen=True, slots=True)
class _Owner:
    # Whose run set it is: an experiment's side, or no one's for a loose one.
    experiment: str
    side: RunSetSide
    config_ids: tuple[str, ...]


async def run_experiment(parts: BenchParts, name: str, settings_file: Path) -> int:
    """Run the planned experiment's baseline, then its candidate, then the gate.

    `settings_file` says where a side that is a stored config runs.
    """
    refused = _process_fault(parts, HARNESS)
    revision = parts.revision()
    refused = refused or revision_fault(revision, clean=True)
    if refused is not None:
        return parts.refuse(refused)
    rows = await ledger_rows(parts)
    if isinstance(rows, Failure):
        return parts.refuse(rows.message)
    plan = _plan_of(rows, name)
    if plan is None:
        return parts.refuse(
            f'No plan named {name}. Run "lamplighter bench plan" first.'
        )
    stale = _stale(parts, plan, revision)
    if stale is not None:
        return parts.refuse(stale)
    for side in _SIDES:
        code = await _side(parts, plan, side, revision, settings_file)
        if code != 0:
            return code
    return await _decide(parts, plan)


async def run_loose(
    parts: BenchParts,
    name: str,
    harness: str,
    tasks: Sequence[str],
    settings_file: Path,
    note: str,
    task_set: TaskSet,
) -> int:
    """Run one run set outside any experiment: the gate's dev set, or a whole tier.

    With chosen tasks, no row is written: the run set is not one of the
    whole set.
    """
    revision = parts.revision()
    refused = _process_fault(parts, harness) or revision_fault(revision, clean=False)
    if refused is not None:
        return parts.refuse(refused)
    rows = await ledger_rows(parts)
    if isinstance(rows, Failure):
        return parts.refuse(rows.message)
    if any(_loose_name(r) == name for r in rows):
        return parts.refuse(f"A run set named {name} exists.")
    chosen = _dev_tasks(parts, tasks, task_set)
    if isinstance(chosen, str):
        return parts.refuse(chosen)
    settings = loaded(parts, settings_file)
    if isinstance(settings, str):
        return parts.refuse(settings)
    made = _loose_job(parts, name, harness, chosen, settings, revision)
    if isinstance(made, str):
        return parts.refuse(made)
    job, planned = made
    if harness != HARNESS:
        # Harbor's own agents never read the settings, so never the screen.
        return await _loose_run(parts, job, planned, settings.config, tasks, note)
    fault = _screen_fault(parts, BASELINE_BENCH_PORT, settings.config.screen)
    if fault is not None:
        return parts.refuse(fault)
    return await _screened(
        parts,
        BASELINE_BENCH_PORT,
        settings.config.screen,
        lambda: _loose_run(parts, job, planned, settings.config, tasks, note),
    )


async def _loose_run(
    parts: BenchParts,
    job: Job,
    planned: RunSetPlan,
    config: Config,
    tasks: Sequence[str],
    note: str,
) -> int:
    found = await _whole(parts, job, planned, config)
    if isinstance(found, int):
        return found
    if tasks:
        print("It ran on chosen tasks, so no row is written.", file=parts.out)
        return 0
    ids = (planned.portable_config_id,) if planned.harness == HARNESS else ()
    return await _written(parts, job, *found, _Owner("", "", ids), note)


def _dev_tasks(
    parts: BenchParts, tasks: Sequence[str], task_set: TaskSet
) -> _Chosen | str:
    view = task_view(parts.root, task_set)
    if isinstance(view, Failure):
        return view.message
    rule = parts.rule()
    if isinstance(rule, Failure):
        return rule.message
    if view.split is None:
        return view.faults[0]
    chosen = tuple(tasks) or view.split.dev
    missing = next((task for task in chosen if task not in view.groups), None)
    if missing is not None:
        return f"There is no task named {missing}."
    if any(view.side(task) != "dev" for task in chosen):
        return HELD_OUT
    split = "dev" if task_set.split is not None else task_set.name
    return _Chosen(task_set, chosen, view.hash, rule.trials_per_task, split)


def _loose_job(
    parts: BenchParts,
    name: str,
    harness: str,
    chosen: _Chosen,
    settings: LoadedSettings,
    revision: str,
) -> tuple[Job, RunSetPlan] | str:
    model = settings.config.default_model().profile
    planned = RunSetPlan(
        run_set=name,
        harness=harness,
        portable_config_id="",
        code_revision=revision,
        task_set_hash=chosen.task_set_hash,
        split=chosen.split,
        trials_per_task=chosen.trials_per_task,
        tasks=chosen.tasks,
        model=model.model,
        provider=model.adapter,
        models=(),
        ladders=(),
    )
    attempts = chosen.trials_per_task
    if harness != HARNESS:
        # A baseline installs itself, so its container has a network.
        agent = RunnerAgentSpec("runner", harness, model.model, BASELINES[harness])
        pace = _pace(parts, settings.config)
        folder = chosen.task_set.folder
        return Job(name, chosen.tasks, attempts, pace, True, agent, folder), planned
    copy = _settings_copy(parts, name, settings)
    if isinstance(copy, str):
        return copy
    if copy.sha256 != settings.sha256:
        return f"The run set {name} was started with other settings, in {copy.path}."
    planned = dataclasses.replace(
        planned,
        portable_config_id=copy.portable_id,
        models=_models(copy.config),
        ladders=_ladders(copy.config),
    )
    job = _harness_job(parts, name, chosen, copy, revision)
    return job, planned


def _process_fault(parts: BenchParts, harness: str) -> str | None:
    if harness == HARNESS:
        found = parts.secrets.get(KEY_NAME)
        if isinstance(found, Failure):
            return key_refusal(found, KEY_NAME)
    elif not parts.environ.get(ENV_KEY):
        return NO_KEY
    if parts.user[0] == 0:
        return AS_ROOT
    if harness == "claude-code" and parts.environ.get(CAPPED) != "yes":
        return NOT_CAPPED
    return None


def _stale(parts: BenchParts, plan: PlanRow, revision: str) -> str | None:
    view = task_view(parts.root, GATE)
    if isinstance(view, Failure):
        return view.message
    rule = parts.rule()
    if isinstance(rule, Failure):
        return rule.message
    now = (view.hash, revision, rule_hash(rule))
    planned = (plan.body.task_set_hash, plan.code_revision, plan.body.rule_hash)
    return STALE_PLAN if now != planned else None


async def _side(
    parts: BenchParts, plan: PlanRow, side: Side, revision: str, settings_file: Path
) -> int:
    rows = await ledger_rows(parts)
    if isinstance(rows, Failure):
        return parts.refuse(rows.message)
    if any(isinstance(r, RunSetRow) and _of(r, plan, side) for r in rows):
        return 0
    name = f"{plan.experiment}--{side}"
    planned_id = plan.config_ids[_SIDES.index(side)]
    started = any(isinstance(r, StartRow) and _of(r, plan, side) for r in rows)
    copy = _checked_copy(parts, plan, side, settings_file, started)
    if isinstance(copy, str):
        return parts.refuse(copy)
    port = _SCREEN_PORTS[side]
    fault = _screen_fault(parts, port, copy.config.screen)
    if fault is not None:
        return parts.refuse(fault)
    if not started:
        start = StartRow(
            kind="start",
            row_id=parts.ids.new_id(),
            at=utc_text(parts.clock.now()),
            experiment=plan.experiment,
            config_ids=(planned_id,),
            code_revision=revision,
            body=StartBody(side=side, run_set=name, split=plan.body.split),
        )
        failed = await parts.ledger.append(start)
        if failed is not None:
            return parts.refuse(failed.message)
    planned = RunSetPlan(
        run_set=name,
        harness=HARNESS,
        portable_config_id=planned_id,
        code_revision=revision,
        task_set_hash=plan.body.task_set_hash,
        split=plan.body.split,
        trials_per_task=plan.body.trials_per_task,
        tasks=plan.body.tasks,
        model=copy.config.default_model().profile.model,
        provider=copy.config.default_model().profile.adapter,
        models=_models(copy.config),
        ladders=_ladders(copy.config),
    )
    body = plan.body
    gate = _Chosen(
        GATE, body.tasks, body.task_set_hash, body.trials_per_task, body.split
    )
    job = _harness_job(parts, name, gate, copy, revision)

    async def run() -> int:
        found = await _whole(parts, job, planned, copy.config)
        if isinstance(found, int):
            return found
        owner = _Owner(plan.experiment, side, (planned_id,))
        return await _written(parts, job, *found, owner, "")

    return await _screened(parts, port, copy.config.screen, run)


def _screen_fault(parts: BenchParts, port: int, screen: ScreenSettings) -> str | None:
    # Checked before the run set starts, and for a side before its start
    # row, so a screen that could not be served costs no trial.
    return parts.screen_fault(port, screen) if screen.enabled else None


async def _screened(
    parts: BenchParts,
    port: int,
    screen: ScreenSettings,
    run: Callable[[], Awaitable[int]],
) -> int:
    # A screen that is on is served for this run set alone, and stopped
    # after it. One that cannot be served stops the run set before its
    # first trial, since every trial would save its results unscreened.
    if not screen.enabled:
        return await run()
    found = await parts.serve_screen(port, screen, run)
    return parts.refuse(found.message) if isinstance(found, Failure) else found


async def _whole(
    parts: BenchParts, job: Job, planned: RunSetPlan, config: Config
) -> tuple[RunSet, Sequence[TrialFacts]] | int:
    # The job names the code it was planned on, and the checkout must be
    # that code before the job and after it.
    if parts.revision() != planned.code_revision:
        return parts.refuse(CHANGED_DURING)
    print(f"Trials at once: {job.concurrent_trials}.", file=parts.out)
    # A trial's process killed with its reader open leaves its network.
    await parts.sweep(config, parts.errors)
    failed = await parts.jobs.run(job)
    if failed is not None:
        return parts.refuse(failed.message)
    if parts.revision() != planned.code_revision:
        return parts.refuse(CHANGED_DURING)
    found = await parts.jobs.trials(job.run_set)
    if isinstance(found, Failure):
        return parts.refuse(found.message)
    built = run_set(planned, found)
    if isinstance(built, NotWhole):
        return _not_whole(parts, built, planned)
    print(f"The run set {run_set_line(built)}.", file=parts.out)
    return built, found


async def _written(
    parts: BenchParts,
    job: Job,
    built: RunSet,
    found: Sequence[TrialFacts],
    owner: _Owner,
    note: str,
) -> int:
    started, ended = _span(found)
    row = RunSetRow(
        kind="run_set",
        row_id=parts.ids.new_id(),
        at=utc_text(parts.clock.now()),
        experiment=owner.experiment,
        config_ids=owner.config_ids,
        code_revision=built.code_revision,
        body=RunSetBody(
            run_set=_object(built),
            side=owner.side,
            totals=_totals(built),
            started_at=started,
            ended_at=ended,
            concurrent_trials=job.concurrent_trials,
            note=note,
        ),
    )
    failed = await parts.ledger.append(row)
    return 0 if failed is None else parts.refuse(failed.message)


async def _decide(parts: BenchParts, plan: PlanRow) -> int:
    rows = await ledger_rows(parts)
    if isinstance(rows, Failure):
        return parts.refuse(rows.message)
    found = next(
        (
            r
            for r in rows
            if isinstance(r, DecisionRow) and r.experiment == plan.experiment
        ),
        None,
    )
    if found is None:
        decided = _decision(rows, plan)
        if isinstance(decided, Failure):
            return parts.refuse(decided.message)
        found = DecisionRow(
            kind="decision",
            row_id=parts.ids.new_id(),
            at=utc_text(parts.clock.now()),
            experiment=plan.experiment,
            config_ids=plan.config_ids,
            code_revision=parts.revision(),
            body=DecisionBody(
                decision=_object(decided),
                held_out_uses=held_out_uses(rows),
                same_config=plan.config_ids[0] == plan.config_ids[1],
            ),
        )
        failed = await parts.ledger.append(found)
        if failed is not None:
            return parts.refuse(failed.message)
        rows.append(found)
    for line in decision_lines(from_stored(GateDecision, found.body.decision)):
        print(line, file=parts.out)
    print(noise_floor_line(rows), file=parts.out)
    return 0


def _decision(rows: list[LedgerRow], plan: PlanRow) -> GateDecision | Failure:
    # The run sets are read back from the ledger, so what is compared is
    # exactly what was recorded.
    sides = {
        r.body.side: from_stored(RunSet, r.body.run_set)
        for r in rows
        if isinstance(r, RunSetRow) and r.experiment == plan.experiment
    }
    rule = gate_rule(plan.body.rule)
    if isinstance(rule, Failure):
        return rule
    return compare(sides["baseline"], sides["candidate"], rule)


def _checked_copy(
    parts: BenchParts, plan: PlanRow, side: Side, settings_file: Path, started: bool
) -> LoadedSettings | str:
    # Give the side's copies, checked against the plan, or why not.
    name = f"{plan.experiment}--{side}"
    named = plan.body.baseline if side == "baseline" else plan.body.candidate
    planned_id = plan.config_ids[_SIDES.index(side)]
    if not started:
        # No trial reads a copy before the side's start row is written, so
        # a copy that a refused try left is made again from the files as
        # they are now: a person who fixes a file can carry on.
        dropped = _dropped_copies(parts.run_sets() / name)
        if dropped is not None:
            return dropped
    copy = (
        _stored_copy(parts, name, Path(named.path), settings_file)
        if named.path.endswith(STORED_ENDING)
        else _side_settings_copy(parts, name, Path(named.path))
    )
    if isinstance(copy, str):
        return copy
    if (copy.sha256, copy.portable_id) != (named.sha256, planned_id):
        return (
            f"The {side}'s config, {copy.file()}, is not the one the plan names."
            " Plan a new experiment."
        )
    return copy


def _dropped_copies(folder: Path) -> str | None:
    for copy in (folder / SETTINGS_COPY, folder / CONFIG_COPY):
        try:
            copy.unlink(missing_ok=True)
        except OSError as error:
            return f"The copy {copy} could not be removed: {error.strerror}."
    return None


def _side_settings_copy(
    parts: BenchParts, run_set_name: str, settings: Path
) -> LoadedSettings | str:
    source = loaded(parts, settings)
    return (
        source
        if isinstance(source, str)
        else _settings_copy(parts, run_set_name, source)
    )


def _settings_copy(
    parts: BenchParts, run_set_name: str, source: LoadedSettings
) -> LoadedSettings | str:
    copy = parts.run_sets() / run_set_name / SETTINGS_COPY
    failed = _copied(source.path, copy)
    return failed if failed is not None else loaded(parts, copy)


def _stored_copy(
    parts: BenchParts, run_set_name: str, record: Path, settings_file: Path
) -> LoadedSettings | str:
    # The config and the place are copied apart: the plan names the config,
    # and the place is what this Mac holds when the side starts.
    folder = parts.run_sets() / run_set_name
    record_copy = folder / CONFIG_COPY
    settings_copy = folder / SETTINGS_COPY
    failed = _copied(record, record_copy) or _copied(settings_file, settings_copy)
    return failed if failed is not None else loaded_stored(settings_copy, record_copy)


def _copied(source: Path, copy: Path) -> str | None:
    # Made once, from the file as it is then. A copy that is there is kept,
    # so a job that is carried on runs on the files it started with.
    try:
        if not copy.exists():
            copy.parent.mkdir(parents=True, exist_ok=True)
            temporary = copy.with_name(f"{copy.name}.new")
            temporary.write_bytes(source.read_bytes())
            temporary.replace(copy)
    except OSError as error:
        return f"The copy {copy} could not be made: {error.strerror}."
    return None


def _harness_job(
    parts: BenchParts,
    name: str,
    chosen: _Chosen,
    copy: LoadedSettings,
    revision: str,
) -> Job:
    agent = HarnessAgentSpec(
        kind="harness",
        settings=str(copy.path),
        config=None if copy.record is None else str(copy.record),
        shell_path=parts.settings.shell_path,
        budget_micro_dollars=_run_set_stop(parts, chosen.task_set),
        portable_config_id=copy.portable_id,
        code_revision=revision,
        run_as=parts.user,
    )
    return Job(
        name,
        chosen.tasks,
        chosen.trials_per_task,
        _pace(parts, copy.config),
        False,
        agent,
        chosen.task_set.folder,
    )


def _run_set_stop(parts: BenchParts, task_set: TaskSet) -> int:
    # A tier's run set has a stop of its own: fifteen trials of a very hard
    # tier can pass the gate's stop with nothing wrong.
    if task_set.split is None:
        return parts.settings.tier_run_set_max_micro_dollars
    return parts.settings.run_set_max_micro_dollars


def _models(config: Config) -> tuple[ConfigModel, ...]:
    return tuple(ConfigModel(e.name, e.profile.model) for e in config.models)


def _ladders(config: Config) -> tuple[ConfigLadder, ...]:
    return tuple(ConfigLadder(route.id, route.models) for route in config.routes)


def _pace(parts: BenchParts, config: Config) -> int:
    # A server on this Mac runs only its own number of requests at once and
    # queues the rest, and a trial waiting there spends its seconds idle.
    # A trial is never kept here, so a model only a private route names is
    # never asked and does not slow the trials.
    ladder = route_for(config.routes, kept_here=False).models
    local = [
        e.profile.concurrent_requests
        for e in config.models
        if e.profile.stays_on_mac and e.name in ladder
    ]
    return min([parts.settings.concurrent_trials, *local])


def _not_whole(parts: BenchParts, found: NotWhole, planned: RunSetPlan) -> int:
    for count in found.counts:
        print(
            f"{count.task}: {count.found} of {planned.trials_per_task} trials"
            " have a result.",
            file=parts.errors,
        )
    if found.versions:
        print(
            f"The trials ran on more than one harness: {', '.join(found.versions)}.",
            file=parts.errors,
        )
    return parts.refuse(
        f"The run set {planned.run_set} is not whole. Run the same command again"
        " to carry on with the trials that are missing."
    )


def _plan_of(rows: Sequence[LedgerRow], name: str) -> PlanRow | None:
    return next(
        (r for r in rows if isinstance(r, PlanRow) and r.experiment == name), None
    )


def _of(row: StartRow | RunSetRow, plan: PlanRow, side: Side) -> bool:
    return row.experiment == plan.experiment and row.body.side == side


def _loose_name(row: LedgerRow) -> object:
    if isinstance(row, RunSetRow) and not row.experiment:
        return row.body.run_set.get("run_set")
    return None


def _span(found: Sequence[TrialFacts]) -> tuple[str, str]:
    starts = [datetime.fromisoformat(f.started_at) for f in found]
    ends = [
        s + timedelta(milliseconds=f.ms) for s, f in zip(starts, found, strict=True)
    ]
    return utc_text(min(starts)), utc_text(max(ends))


def _totals(built: RunSet) -> JsonObject:
    trials = built.trials
    priced = [t.micro_dollars for t in trials if t.micro_dollars is not None]
    return {
        "trials": len(trials),
        "pass": sum(t.outcome == "pass" for t in trials),
        "fail": sum(t.outcome == "fail" for t in trials),
        "infra": sum(t.outcome == "infra" for t in trials),
        "micro_dollars": sum(priced),
        "unpriced_trials": len(trials) - len(priced),
        "input_uncached": sum(t.tokens.uncached for t in trials),
        "cache_read": sum(t.tokens.read for t in trials),
        "cache_write": sum(t.tokens.written for t in trials),
        "output": sum(t.tokens.output for t in trials),
        "ms": sum(t.ms for t in trials),
    }


def _object(value: object) -> JsonObject:
    plain = to_plain(value)
    assert isinstance(plain, dict)
    return plain

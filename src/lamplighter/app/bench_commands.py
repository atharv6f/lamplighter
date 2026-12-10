"""The parts of `lamplighter bench` beside `run`: tasks, check, plan, ledger and show.

Each part is a function of the parts it is given and gives the exit code:
0 when it did its job, 1 when it refused or a check failed.
"""

import argparse
from collections.abc import Callable, Collection, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Literal

from lamplighter.app.bench_cases import CHECK_OUTPUT
from lamplighter.app.bench_lines import ledger_line, noise_floor_line
from lamplighter.app.bench_parts import (
    AS_ROOT,
    BenchParts,
    LoadedSettings,
    ledger_rows,
    loaded,
    loaded_stored,
    revision_fault,
    task_view,
)
from lamplighter.app.bench_run import (
    BASELINES,
    STORED_ENDING,
    run_experiment,
    run_loose,
)
from lamplighter.app.bench_show import transcript_lines
from lamplighter.app.config import read_place
from lamplighter.app.stored_configs import configs_folder, stored_id
from lamplighter.app.task_files import GATE, TASK_SETS, TaskSet
from lamplighter.app.task_set_view import TaskSetView
from lamplighter.bench import (
    HARNESS,
    RULE_PREFIX,
    RULES_FILE,
    GateRule,
    Split,
    harness_outcome,
    read_record,
    rule_hash,
)
from lamplighter.ports import (
    AgentSpec,
    CorrectionBody,
    CorrectionRow,
    DecisionRow,
    Failure,
    Job,
    LedgerRow,
    PlanBody,
    PlanRow,
    ReferenceAgentSpec,
    RunnerAgentSpec,
    RunSetRow,
    SettingsFile,
    SplitName,
    TrialFacts,
    row_text,
    to_plain,
    utc_text,
)

ORACLE_ATTEMPTS = 3

# One side of a plan as the command line names it: the path of a settings
# file, or a stored config by its id or a start of one.
type SideName = Path | str

# The two sides of the split an experiment of the gate is planned on. A
# guard experiment holds tasks of both, so it is planned only by
# `plan_guard_experiment`, never as a use of the held-out set.
type GateSplit = Literal["dev", "held_out"]


def add_bench_parts(bench: argparse.ArgumentParser) -> None:
    """Add the six parts of `bench` to its parser."""
    parts = bench.add_subparsers(dest="action", required=True)
    tasks = parts.add_parser("tasks", help="list and check the tasks and the split")
    check = parts.add_parser(
        "check", help="run the reference solution and nothing on each task"
    )
    plan = parts.add_parser(
        "plan", help="plan an experiment of two settings files or stored configs"
    )
    plan.add_argument("name")
    plan.add_argument("--baseline-config", metavar="ID")
    candidate = plan.add_mutually_exclusive_group(required=True)
    candidate.add_argument("--candidate", type=Path)
    candidate.add_argument("--candidate-config", metavar="ID")
    plan.add_argument("--split", choices=("dev", "held_out"), default="held_out")
    plan.add_argument("--note", default="")
    run = parts.add_parser("run", help="run a planned experiment, or a loose run set")
    which = run.add_mutually_exclusive_group(required=True)
    which.add_argument("name", nargs="?")
    which.add_argument("--experiment")
    run.add_argument("--harness", choices=(HARNESS, *BASELINES), default=HARNESS)
    run.add_argument("--task", action="append", default=[])
    run.add_argument("--note", default="")
    for part in (tasks, check, run):
        part.add_argument(
            "--set", dest="task_set", choices=tuple(TASK_SETS), default=GATE.name
        )
    ledger = parts.add_parser("ledger", help="print the ledger, or correct a row")
    ledger.add_argument("--experiment")
    ledger.add_argument("--correct", metavar="ROW")
    ledger.add_argument("--note")
    show = parts.add_parser("show", help="print one trial's transcript")
    show.add_argument("run_set")
    show.add_argument("task")
    show.add_argument("--attempt", type=int, default=1)


async def bench_command(
    parts: BenchParts, args: argparse.Namespace, settings_file: Path
) -> int:
    """Run the part of `bench` the command line names.

    `settings_file` is the settings file the command line was given: the
    baseline of a plan that names no stored baseline, the harness of a
    loose run set, and where a stored config runs.
    """
    match args.action:
        case "tasks":
            return list_tasks(parts, TASK_SETS[args.task_set])
        case "check":
            return await check_tasks(parts, TASK_SETS[args.task_set])
        case "plan":
            split: GateSplit = args.split
            # By whether an option was given, so an empty id is refused as
            # one that names no stored config.
            baseline: SideName = (
                settings_file if args.baseline_config is None else args.baseline_config
            )
            candidate: SideName = (
                args.candidate
                if args.candidate_config is None
                else args.candidate_config
            )
            sides = (baseline, candidate)
            return await plan_experiment(
                parts, args.name, settings_file, sides, split, args.note
            )
        case "run":
            return await _run(parts, args, settings_file)
        case "ledger":
            return await _ledger(parts, args)
        case _:
            return await show_trial(parts, args.run_set, args.task, args.attempt)


def list_tasks(parts: BenchParts, task_set: TaskSet) -> int:
    """Print each task with its group and side, every fault, and the task set hash."""
    view = task_view(parts.root, task_set)
    if isinstance(view, Failure):
        return parts.refuse(view.message)
    for task, group in view.groups.items():
        print(f"{task}  {group or '?'}  {view.side(task) or '?'}", file=parts.out)
    print(f"task set hash: {view.hash}", file=parts.out)
    for fault in view.faults:
        print(fault, file=parts.errors)
    return 1 if view.faults else 0


async def plan_experiment(
    parts: BenchParts,
    name: str,
    settings_file: Path,
    sides: tuple[SideName, SideName],
    split: GateSplit,
    note: str,
) -> int:
    """Write the plan of an experiment: its rule, tasks and the files of its two sides.

    `sides` are the baseline and the candidate. A stored config is looked
    up in the store that `settings_file` names, and must run where that
    file says. Nothing is written to the store.
    """
    return await _plan(
        parts,
        name,
        settings_file,
        sides,
        split,
        lambda found, _: found.dev if split == "dev" else found.held_out,
        note,
    )


async def plan_guard_experiment(
    parts: BenchParts,
    name: str,
    settings_file: Path,
    sides: tuple[SideName, SideName],
    guard_groups: Collection[str],
    note: str,
) -> int:
    """Write the plan of a guard experiment: the tasks of `guard_groups` in both sets.

    Its split is `guard`, so it is no use of the held-out set. Otherwise
    it is planned as `plan_experiment` plans.
    """

    def guarded(found: Split, groups: Mapping[str, str]) -> tuple[str, ...]:
        return guard_tasks(found, groups, guard_groups)

    return await _plan(parts, name, settings_file, sides, "guard", guarded, note)


def guard_tasks(
    found: Split, groups: Mapping[str, str], guard_groups: Collection[str]
) -> tuple[str, ...]:
    """Give the tasks of both sides of the split whose group is a guard group."""
    return tuple(
        task
        for task in (*found.dev, *found.held_out)
        if groups.get(task) in guard_groups
    )


async def _plan(
    parts: BenchParts,
    name: str,
    settings_file: Path,
    sides: tuple[SideName, SideName],
    split: SplitName,
    tasks_of: Callable[[Split, Mapping[str, str]], tuple[str, ...]],
    note: str,
) -> int:
    rows = await ledger_rows(parts)
    if isinstance(rows, Failure):
        return parts.refuse(rows.message)
    if any(_names(row, name) for row in rows):
        return parts.refuse(f"The name {name} is taken.")
    revision = parts.revision()
    inputs = await _plan_inputs(parts, revision, settings_file, sides)
    if isinstance(inputs, str):
        return parts.refuse(inputs)
    base, cand, rule, view, found = inputs
    tasks = tasks_of(found, view.groups)
    plain_rule = to_plain(rule)
    assert isinstance(plain_rule, dict)
    row = PlanRow(
        kind="plan",
        row_id=parts.ids.new_id(),
        at=utc_text(parts.clock.now()),
        experiment=name,
        config_ids=(base.portable_id, cand.portable_id),
        code_revision=revision,
        body=PlanBody(
            rule=plain_rule,
            rule_hash=rule_hash(rule),
            split=split,
            task_set_hash=view.hash,
            tasks=tasks,
            trials_per_task=rule.trials_per_task,
            baseline=SettingsFile(str(base.file().resolve()), base.sha256),
            candidate=SettingsFile(str(cand.file().resolve()), cand.sha256),
            harbor_version=parts.harbor_version,
            note=note,
        ),
    )
    failed = await parts.ledger.append(row)
    if failed is not None:
        return parts.refuse(failed.message)
    print(
        f"Planned {name}: {len(tasks)} tasks on the {split} set,"
        f" {rule.trials_per_task} trials each.",
        file=parts.out,
    )
    if base.portable_id == cand.portable_id:
        print("The two configs are the same: it is an A/A experiment.", file=parts.out)
    return 0


async def show_ledger(parts: BenchParts, experiment: str | None) -> int:
    """Print one line per row, or one experiment's rows in full with the noise floor."""
    rows = await ledger_rows(parts)
    if isinstance(rows, Failure):
        return parts.refuse(rows.message)
    if experiment is None:
        for row in rows:
            print(ledger_line(row), file=parts.out)
        return 0
    chosen = [row for row in rows if row.experiment == experiment]
    if not chosen:
        return parts.refuse(f"The ledger has no row of {experiment}.")
    for row in chosen:
        print(row_text(row), file=parts.out)
        if isinstance(row, DecisionRow):
            print(noise_floor_line(rows), file=parts.out)
    return 0


async def correct_row(parts: BenchParts, row_id: str, note: str) -> int:
    """Add a note about a row. It changes nothing any rule reads."""
    rows = await ledger_rows(parts)
    if isinstance(rows, Failure):
        return parts.refuse(rows.message)
    target = next((row for row in rows if row.row_id == row_id), None)
    if target is None:
        return parts.refuse(f"The ledger has no row {row_id}.")
    row = CorrectionRow(
        kind="correction",
        row_id=parts.ids.new_id(),
        at=utc_text(parts.clock.now()),
        experiment=target.experiment,
        config_ids=(),
        code_revision=parts.revision(),
        body=CorrectionBody(corrects=row_id, note=note),
    )
    failed = await parts.ledger.append(row)
    if failed is not None:
        return parts.refuse(failed.message)
    print(f"Added the correction {row.row_id} of {row_id}.", file=parts.out)
    return 0


async def check_tasks(parts: BenchParts, task_set: TaskSet) -> int:
    """Run the reference solution 3 times and nothing once on every task.

    The reference solution runs as this process's user, as a trial's
    commands do, so a task that only root could do breaks the rule. Each
    run has job folders of its own, named with a new id, so an old result
    is never read as a new one. No model sees a task, so no row is written
    and it is not a use of the held-out set. A task with a rules file must
    print one of its lines when doing nothing fails, and no "Rule: " line
    the file does not list.
    """
    if parts.user[0] == 0:
        return parts.refuse(AS_ROOT)
    view = task_view(parts.root, task_set)
    if isinstance(view, Failure):
        return parts.refuse(view.message)
    tasks = tuple(view.groups)
    if not tasks:
        return parts.refuse("There is no task to check.")
    stamp = parts.ids.new_id()
    found: list[Sequence[TrialFacts]] = []
    runs: tuple[tuple[str, AgentSpec, int], ...] = (
        ("reference", ReferenceAgentSpec("reference", parts.user), ORACLE_ATTEMPTS),
        ("nop", RunnerAgentSpec("runner", "nop", None, {}), 1),
    )
    for name, spec, attempts in runs:
        pace = parts.settings.concurrent_trials
        job = Job(
            f"{stamp}-{name}", tasks, attempts, pace, False, spec, task_set.folder
        )
        failed = await parts.check_jobs.run(job)
        if failed is not None:
            return parts.refuse(failed.message)
        trials = await parts.check_jobs.trials(job.run_set)
        if isinstance(trials, Failure):
            return parts.refuse(trials.message)
        found.append(trials)
    oracle, nop = found
    broken = 0
    for task in tasks:
        faults = _check_faults(task, oracle, nop)
        faults.extend(_nop_rule_faults(parts.root / task_set.folder / task, nop))
        broken += bool(faults)
        for line in faults:
            print(line, file=parts.errors)
    print(f"{len(tasks) - broken} of {len(tasks)} tasks kept the rule.", file=parts.out)
    return 1 if broken else 0


async def show_trial(parts: BenchParts, run_set: str, task: str, attempt: int) -> int:
    """Print one trial's transcript from its export, and its outcome."""
    found = await parts.jobs.trials(run_set)
    if isinstance(found, Failure):
        return parts.refuse(found.message)
    of_task = sorted((f for f in found if f.task == task), key=_started)
    if not 1 <= attempt <= len(of_task):
        return parts.refuse(f"{run_set} has no trial {attempt} of {task}.")
    facts = of_task[attempt - 1]
    folder = Path(facts.folder)
    events = folder / "harness" / "export" / "events.jsonl"
    try:
        lines = transcript_lines(events.read_text(encoding="utf-8"))
    except FileNotFoundError:
        lines = [
            f"{folder} has no export of this harness. Harbor keeps an agent's own"
            f" log in {folder / 'agent'}."
        ]
    except OSError as error:
        return parts.refuse(f"{events} could not be read: {error.strerror}.")
    for line in lines:
        print(line, file=parts.out)
    record = None if facts.record is None else read_record(facts.record)
    if record is None:
        print(f"No trial record. The check ended: {facts.check}.", file=parts.out)
        return 0
    outcome = harness_outcome(record, facts.check)
    reason = "" if outcome.reason is None else f", {outcome.reason}"
    print(f"Outcome: {outcome.kind}{reason}.", file=parts.out)
    return 0


async def _run(parts: BenchParts, args: argparse.Namespace, settings_file: Path) -> int:
    task_set = TASK_SETS[args.task_set]
    if args.experiment is None:
        harness: str = args.harness
        return await run_loose(
            parts, args.name, harness, args.task, settings_file, args.note, task_set
        )
    if args.harness != HARNESS or args.task or args.note or task_set != GATE:
        return parts.refuse(
            "--harness, --task, --note and --set are for a loose run set."
        )
    return await run_experiment(parts, args.experiment, settings_file)


async def _ledger(parts: BenchParts, args: argparse.Namespace) -> int:
    if args.correct is None:
        if args.note is not None:
            return parts.refuse("--note goes with --correct.")
        return await show_ledger(parts, args.experiment)
    if args.note is None or args.experiment is not None:
        return parts.refuse("--correct takes --note, and no --experiment.")
    return await correct_row(parts, args.correct, args.note)


async def _plan_inputs(
    parts: BenchParts,
    revision: str,
    settings_file: Path,
    sides: tuple[SideName, SideName],
) -> tuple[LoadedSettings, LoadedSettings, GateRule, TaskSetView, Split] | str:
    # In the order of the refusals of `bench plan`.
    fault = revision_fault(revision, clean=True)
    if fault is not None:
        return fault
    base = await _side_loaded(parts, settings_file, sides[0])
    if isinstance(base, str):
        return base
    cand = await _side_loaded(parts, settings_file, sides[1])
    if isinstance(cand, str):
        return cand
    rule = parts.rule()
    if isinstance(rule, Failure):
        return rule.message
    view = task_view(parts.root, GATE)
    if isinstance(view, Failure):
        return view.message
    if view.faults or view.split is None:
        return view.faults[0]
    return base, cand, rule, view, view.split


async def _side_loaded(
    parts: BenchParts, settings_file: Path, side: SideName
) -> LoadedSettings | str:
    if isinstance(side, Path):
        if str(side.resolve()).endswith(STORED_ENDING):
            return (
                f"A settings file whose name ends {STORED_ENDING} would be read"
                f" back as a stored config: {side}."
            )
        return loaded(parts, side)
    try:
        store_dir = read_place(settings_file).store.dir
    except (OSError, ValueError) as error:
        return f"{settings_file}: {error}"
    config_id = await stored_id(parts.configs(store_dir), side)
    if isinstance(config_id, Failure):
        return config_id.message
    record = configs_folder(store_dir) / f"{config_id}{STORED_ENDING}"
    found = loaded_stored(settings_file, record)
    if isinstance(found, str) or found.sha256 == config_id:
        return found
    return f"The stored config {record} does not hold the config of its name."


def _names(row: LedgerRow, name: str) -> bool:
    if isinstance(row, PlanRow):
        return row.experiment == name
    if isinstance(row, RunSetRow) and not row.experiment:
        return row.body.run_set.get("run_set") == name
    return False


def _check_faults(
    task: str, oracle: Sequence[TrialFacts], nop: Sequence[TrialFacts]
) -> list[str]:
    faults: list[str] = []
    passed = sum(f.check == "passed" for f in oracle if f.task == task)
    if passed != ORACLE_ATTEMPTS:
        faults.append(
            f"{task}: the reference solution passed {passed} of"
            f" {ORACLE_ATTEMPTS} trials."
        )
    ends = [f.check for f in nop if f.task == task]
    if ends != ["failed"]:
        faults.append(
            f"{task}: doing nothing should fail once, and the check ended:"
            f" {', '.join(ends) or 'with no trial'}."
        )
    return faults


def _nop_rule_faults(task_folder: Path, nop: Sequence[TrialFacts]) -> list[str]:
    # The loop shows its proposer only check lines that the task's rules
    # file lists, so a check that broke a rule should print one of them,
    # and a "Rule: " line it prints should be one of them. The task rules
    # hold each listed line in the check's code, but only a run shows the
    # line as it is printed, with nothing beside it.
    rules = {
        line
        for line in _stripped_lines(task_folder / RULES_FILE)
        if line.startswith(RULE_PREFIX)
    }
    if not rules:
        return []
    task = task_folder.name
    faults: list[str] = []
    for facts in (f for f in nop if f.task == task and f.check == "failed"):
        printed = _stripped_lines(Path(facts.folder) / CHECK_OUTPUT)
        faults.extend(
            f"{task}: doing nothing printed {line!r}, which {RULES_FILE} does not list."
            for line in dict.fromkeys(printed)
            if line.startswith(RULE_PREFIX) and line not in rules
        )
        if not rules.intersection(printed):
            faults.append(f"{task}: doing nothing printed no line {RULES_FILE} lists.")
    return faults


def _stripped_lines(path: Path) -> list[str]:
    # A task with no rules file, such as a tier's, has no rule lines, and a
    # check that printed nothing leaves no output.
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
        return [line.strip() for line in text.splitlines()]
    except FileNotFoundError:
        return []


def _started(facts: TrialFacts) -> tuple[datetime, str]:
    return datetime.fromisoformat(facts.started_at), facts.runner_name

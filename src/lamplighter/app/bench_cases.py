"""The failure cases of the bench: each failed trial of a dev run set, with its run.

A held-out run set is never opened, so nothing of a held-out trial can
become a case.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from lamplighter.app.capture_sources import EXPORTED_EVENTS, exported_events
from lamplighter.app.task_files import GATE
from lamplighter.bench import HARNESS, RunSet
from lamplighter.core import (
    CONFIG_CHARS,
    RULE_PREFIX,
    Case,
    case_id,
    case_types,
    ran_outside,
    source_cases,
    trial_run,
)
from lamplighter.ports import (
    BenchJobs,
    Event,
    Failure,
    LedgerRow,
    RolloutRow,
    RunSetRow,
    TrialFacts,
    from_stored,
)

# Where Harbor saves what a trial's check printed, in the trial's folder.
CHECK_OUTPUT = Path("verifier") / "test-stdout.txt"
# The file in a task's tests folder that lists its check's rule messages.
RULES_FILE = "rules.txt"
SOURCE = "bench_cases"


@dataclass(frozen=True, slots=True)
class FoundCase:
    """A case, with its run's events and its check's output, to make its packet.

    `config_id` is the whole id of the run's config, of which the case
    shows the start. `rules` are its check's rule messages.
    `started_at` is when the trial started, to put the newest first.
    """

    case: Case
    config_id: str
    events: tuple[Event, ...]
    check_output: str | None
    rules: frozenset[str]
    started_at: datetime


async def bench_cases(
    root: Path,
    ledger: Sequence[LedgerRow],
    jobs: BenchJobs,
    rollout: Sequence[RolloutRow],
    held_out: Collection[str],
) -> list[FoundCase] | Failure:
    """Give the case of each failed trial of every dev run set, newest first.

    Only run sets of this harness are read, since another harness saves no
    events. `root` is the checkout, which holds each task's check. `held_out`
    names the held-out tasks, so that a case one of them was made from is
    marked. A trial's export that cannot be read stops the listing, since
    without it the case's marks cannot be known.
    """
    marks = _Marks(case_types(rollout), source_cases(rollout, held_out))
    checks: dict[str, frozenset[str]] = {}
    found: list[FoundCase] = []
    for run_set in harness_dev_run_sets(ledger):
        trials = await jobs.trials(run_set.run_set)
        if isinstance(trials, Failure):
            return trials
        by_runner = {facts.runner_name: facts for facts in trials}
        for trial in run_set.trials:
            facts = by_runner.get(trial.runner_name)
            if trial.outcome != "fail" or facts is None:
                continue
            task = trial.task
            rules = checks[task] if task in checks else check_rules(root, task)
            if isinstance(rules, Failure):
                return rules
            checks[task] = rules
            run = trial_run(run_set.run_set, trial.task, trial.attempt)
            one = _found(run, run_set, facts, marks, rules)
            if isinstance(one, Failure):
                return one
            found.append(one)
    return sorted(found, key=lambda one: one.started_at, reverse=True)


def harness_dev_run_sets(rows: Sequence[LedgerRow]) -> list[RunSet]:
    """Give every run set of the harness on the dev split, in the ledger's order.

    A held-out run set is never given, and nor is a run of the reference
    solution, which saves no events.
    """
    return [
        from_stored(RunSet, row.body.run_set)
        for row in rows
        if isinstance(row, RunSetRow)
        and row.body.run_set.get("split") == "dev"
        and row.body.run_set.get("harness") == HARNESS
    ]


@dataclass(frozen=True, slots=True)
class _Marks:
    # What the rollout ledger says of every case: its type and its sources.
    types: Mapping[str, str]
    held_out_sources: Collection[str]


def _found(
    run: str, run_set: RunSet, facts: TrialFacts, marks: _Marks, rules: frozenset[str]
) -> FoundCase | Failure:
    folder = Path(facts.folder)
    events = exported_events(folder / EXPORTED_EVENTS)
    if isinstance(events, Failure):
        return events
    output = _check_output(folder)
    if isinstance(output, Failure):
        return output
    case = case_id("bench", run)
    started = datetime.fromisoformat(facts.started_at).astimezone(UTC)
    made = Case(
        case=case,
        source="bench",
        run=run,
        when=started.date().isoformat(),
        config=run_set.portable_config_id[:CONFIG_CHARS],
        # A trial runs on made-up tasks, never on your own sessions.
        private=False,
        from_outside=ran_outside(events),
        held_out_source=case in marks.held_out_sources,
        failure_type=marks.types.get(case),
    )
    return FoundCase(made, run_set.portable_config_id, events, output, rules, started)


def check_rules(root: Path, task: str) -> frozenset[str] | Failure:
    """Give a gate task's rule messages, from its check's rules file in `root`.

    Each is a line of `tests/rules.txt` that starts with `RULE_PREFIX`, as
    the check prints it. A task with no such file, such as a retired one,
    has none, so nothing its check prints is shown after outside text. A
    link on the way is refused, since what it points at may not be the
    author's.
    """
    inside = Path(GATE.folder) / task / "tests" / RULES_FILE
    path = root / inside
    if path.resolve() != root.resolve() / inside:
        return _unreadable(f"The rules file of {task} is reached through a link.")
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return frozenset()
    except OSError as error:
        return _unreadable(
            f"The rules file of {task} could not be read: {error.strerror}."
        )
    lines = (line.strip() for line in text.splitlines())
    return frozenset(line for line in lines if line.startswith(RULE_PREFIX))


def _unreadable(message: str) -> Failure:
    return Failure(kind="unavailable", effect="none", message=message, source=SOURCE)


def _check_output(folder: Path) -> str | None | Failure:
    path = folder / CHECK_OUTPUT
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return None
    except OSError as error:
        return Failure(
            kind="unavailable",
            effect="none",
            message=f"The check's output {path} could not be read: {error.strerror}.",
            source=SOURCE,
        )

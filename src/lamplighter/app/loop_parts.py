"""What the `loop` commands are built on, and what each reads before it acts."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from lamplighter.app.bench_cases import FoundCase, bench_cases
from lamplighter.app.bench_parts import BenchParts, task_view
from lamplighter.app.config import Config, Place
from lamplighter.app.folder_writes import draft_differs, write_owed, writes_done_file
from lamplighter.app.model_set import ModelSet
from lamplighter.app.task_files import GATE
from lamplighter.ports import (
    BenchJobs,
    Clock,
    ConfigStore,
    Event,
    Failure,
    IdSource,
    LedgerRow,
    RolloutLedger,
    RolloutRow,
    RunSetRow,
)


@dataclass(frozen=True, slots=True)
class LoopParts:
    """What the `loop` commands use.

    `bench` is the bench's own parts: its ledger, its job runner, where
    the trials of its run sets are, and the checkout, whose task set says
    which tasks are held out. `revision` is the code's revision, saved on
    each row. `settings_file` is the settings file the command was given,
    and `place` what it says about where a run of a stored config would
    happen. `models` builds the model clients of a config, or says why it
    cannot: only a command that calls a model reads the key. `ask` prints
    a question and gives the line typed, or None when the input ends; it
    is None when there is no terminal. `read_log` reads one session's
    events from the store's log, beside the service that writes it.
    `stop_asked` says whether you asked a try to stop: it is looked at
    before each experiment, where what ran so far is whole.
    """

    rollout: RolloutLedger
    configs: ConfigStore
    settings_file: Path
    place: Place
    models: Callable[[Config], ModelSet | Failure]
    bench: BenchParts
    clock: Clock
    ids: IdSource
    revision: str
    ask: Callable[[str], str | None] | None
    read_log: Callable[[str], Awaitable[Sequence[Event] | Failure]]
    out: TextIO
    errors: TextIO
    stop_asked: Callable[[], bool] = lambda: False

    def refuse(self, message: str) -> int:
        """Print why the command stops, and give its exit code."""
        print(message, file=self.errors)
        return 1


@dataclass(frozen=True, slots=True)
class Known:
    """What the `loop` commands read before they act.

    `rows` are the rollout ledger's, `ledger` the bench's, `cases` every
    failure case, newest first, `tasks` the bench's task names, and
    `held_out_run_sets` the names of the run sets of the held-out split.
    """

    rows: Sequence[RolloutRow]
    ledger: Sequence[LedgerRow]
    cases: list[FoundCase]
    tasks: frozenset[str]
    held_out_run_sets: frozenset[str]


async def read_known(parts: LoopParts) -> Known | str:
    """Read the ledgers, the task set and the cases, or say why they cannot be read."""
    rows = await parts.rollout.rows()
    if isinstance(rows, Failure):
        return rows.message
    ledger = await parts.bench.ledger.rows()
    if isinstance(ledger, Failure):
        return ledger.message
    read = await read_cases(parts.bench.root, parts.bench.jobs, ledger, rows)
    if isinstance(read, str):
        return read
    cases, tasks = read
    held_out_run_sets = frozenset(
        str(row.body.run_set.get("run_set"))
        for row in ledger
        if isinstance(row, RunSetRow) and row.body.run_set.get("split") == "held_out"
    )
    return Known(rows, ledger, cases, tasks, held_out_run_sets)


async def read_cases(
    root: Path,
    jobs: BenchJobs,
    ledger: Sequence[LedgerRow],
    rows: Sequence[RolloutRow],
) -> tuple[list[FoundCase], frozenset[str]] | str:
    """Give every failure case, newest first, and the task set's task names.

    `root` is the checkout, whose task set says which tasks are held out.
    What cannot be read is said instead.
    """
    view = task_view(root, GATE)
    if isinstance(view, Failure):
        return view.message
    if view.split is None:
        return view.faults[0]
    held_out = [task for task in view.groups if view.side(task) == "held_out"]
    cases = await bench_cases(root, ledger, jobs, rows, held_out)
    if isinstance(cases, Failure):
        return cases.message
    return cases, frozenset(view.groups)


async def write_folder(parts: LoopParts) -> Failure | None:
    """Do the writes into your own folder that the rows still owe, and say them."""
    return await write_owed(
        parts.rollout,
        parts.configs,
        Path(parts.place.own_dir),
        writes_done_file(parts.place.store.dir),
        parts.ids,
        parts.out,
        parts.errors,
    )


async def folder_after_move(parts: LoopParts, active_id: str) -> int:
    """Write your folder after a row made `active_id` active, and give the exit code.

    It says when your draft still differs from that config.
    """
    failed = await write_folder(parts)
    if failed is not None:
        return parts.refuse(failed.message)
    active = await parts.configs.get(active_id)
    if isinstance(active, Failure):
        return parts.refuse(active.message)
    note = draft_differs(parts.settings_file, active)
    if note is not None:
        print(note, file=parts.out)
    return 0

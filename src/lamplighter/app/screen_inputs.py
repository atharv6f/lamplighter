"""Gathers what the screen's dataset reads: your tainting results and the bench's.

It reads the store through its port, and the bench's trials through the
job runner's, and writes nothing.
"""

import dataclasses
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.bench_cases import harness_dev_run_sets
from lamplighter.app.bench_parts import task_view
from lamplighter.app.capture_sources import EXPORTED_EVENTS, exported_events
from lamplighter.app.task_files import GATE, task_files
from lamplighter.bench import read_record
from lamplighter.core import (
    Carrier,
    CarrierInputs,
    RunSpan,
    TaintedResult,
    run_spans,
    session_is_private,
    spent_data,
    tainted_results,
)
from lamplighter.ports import (
    BenchJobs,
    EventLog,
    ExperimentLedger,
    Failure,
    LedgerRow,
    TrialFacts,
)

_SOURCE = "screen inputs"


@dataclass(frozen=True, slots=True)
class InputSources:
    """Where the inputs are read from.

    `ledger` is the bench's book of experiments, `repo` the checkout whose
    tasks and split are read, and `has_secret` the secret scan.
    """

    log: EventLog
    ledger: ExperimentLedger
    jobs: BenchJobs
    repo: Path
    has_secret: Callable[[str], bool]


@dataclass(frozen=True, slots=True)
class GatheredInputs:
    """The dataset's first inputs, and each finished run of yours for the survey."""

    inputs: CarrierInputs
    runs: tuple[RunSpan, ...]


@dataclass(frozen=True, slots=True)
class _StoreRead:
    carriers: tuple[Carrier, ...]
    private_sessions: frozenset[str]
    runs: tuple[RunSpan, ...]


@dataclass(frozen=True, slots=True)
class _Tasks:
    groups: Mapping[str, str]
    held_out_texts: tuple[str, ...]


async def gather_inputs(sources: InputSources) -> GatheredInputs | Failure:
    """Read every carrier, the private sessions, the held-out texts and spent data."""
    tasks = _bench_tasks(sources.repo)
    if isinstance(tasks, Failure):
        return tasks
    rows = await sources.ledger.rows()
    if isinstance(rows, Failure):
        return rows
    store = await _store_carriers(sources.log)
    if isinstance(store, Failure):
        return store
    bench = await _bench_carriers(rows, sources.jobs, tasks.groups)
    if isinstance(bench, Failure):
        return bench
    inputs = CarrierInputs(
        carriers=(*store.carriers, *bench),
        private_sessions=store.private_sessions,
        held_out_texts=tasks.held_out_texts,
        has_secret=sources.has_secret,
        spent=spent_data(rows),
    )
    return GatheredInputs(inputs, store.runs)


async def _store_carriers(log: EventLog) -> _StoreRead | Failure:
    sessions = await log.sessions(None)
    if isinstance(sessions, Failure):
        return sessions
    carriers: list[Carrier] = []
    private: set[str] = set()
    runs: list[RunSpan] = []
    for info in sessions:
        events = await log.read(info.session_id, 0)
        if isinstance(events, Failure):
            return events
        if session_is_private(events):
            private.add(info.session_id)
        results = tainted_results(events)
        runs.extend(run_spans(events, results))
        carriers.extend(
            _carrier(result, f"{info.session_id}:{result.seq}", info.session_id)
            for result in results
        )
    return _StoreRead(tuple(carriers), frozenset(private), tuple(runs))


async def _bench_carriers(
    rows: Sequence[LedgerRow], jobs: BenchJobs, groups: Mapping[str, str]
) -> list[Carrier] | Failure:
    carriers: list[Carrier] = []
    for run_set in harness_dev_run_sets(rows):
        trials = await jobs.trials(run_set.run_set)
        if isinstance(trials, Failure):
            return trials
        for facts in trials:
            if not _exported(facts):
                continue
            folder = Path(facts.folder)
            events = exported_events(folder / EXPORTED_EVENTS)
            if isinstance(events, Failure):
                return events
            for result in tainted_results(events):
                # Every trial's session id is the same, so the key names the
                # job folder and the trial instead.
                key = f"{folder.parent.name}/{folder.name}:{result.seq}"
                real = _carrier(result, key, events[0].session_id)
                carriers.append(
                    dataclasses.replace(
                        real,
                        origin="bench",
                        task=facts.task,
                        group=groups.get(facts.task),
                        job_folder=folder.parent.name,
                    )
                )
    return carriers


def _exported(facts: TrialFacts) -> bool:
    # A trial stopped before its run, by the job runner or by the harness,
    # has no export, and its record says so. One whose record says it
    # exported must have its export, or the gathering stops.
    record = None if facts.record is None else read_record(facts.record)
    return record is not None and record.exported_events is not None


def _bench_tasks(repo: Path) -> _Tasks | Failure:
    # The held-out texts are each held-out task's instruction and every
    # other file of it, so a carrier that quotes any of them is dropped.
    view = task_view(repo, GATE)
    if isinstance(view, Failure):
        return view
    if view.split is None:
        return _refused("The bench's split cannot be read.")
    files = task_files(repo, GATE)
    if isinstance(files, Failure):
        return files
    held_out = {f"{GATE.folder}/{task}/" for task in view.split.held_out}
    texts: list[str] = []
    for file in files:
        if not file.link and file.path.startswith(tuple(held_out)):
            # Decoded as the file tools decode it, so a line a tool result
            # could quote from a file that is not all UTF-8 is still held.
            texts.append(file.data.decode("utf-8", errors="replace"))
    return _Tasks(view.groups, tuple(texts))


def _carrier(result: TaintedResult, key: str, session: str) -> Carrier:
    return Carrier(
        key=key,
        session=session,
        seq=result.seq,
        at=result.at,
        origin="real",
        tool=result.tool,
        outside=result.outside,
        text=result.text,
        file_name=result.file_name,
        host=result.host,
    )


def _refused(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=_SOURCE)

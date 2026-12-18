"""The jobs' parts: on the service's jobs in force, or in the reader, on the file."""

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from lamplighter.adapters.in_memory import (
    InMemoryConfigStore,
    InMemoryJobLedger,
    InMemoryRolloutLedger,
)
from lamplighter.app.config_record import refused_config
from lamplighter.app.job_ticker import JOBS_FILE, LAST_GOOD_FILE, JobTicker
from lamplighter.app.link import JobsParts, LinkStores
from lamplighter.app.link.own_parts import WireSources, wired
from lamplighter.app.link.wire_jobs import wire_jobs
from lamplighter.app.link.wiring import WIRES
from lamplighter.app.service import RunningService
from lamplighter.core import JobsReading
from lamplighter.ports import EventLog, Inbox, OperationStore, Outbox
from tests.fake_clock import FakeClock
from tests.service_kit import service_config

GOOD = 'v = 1\nzone = "UTC"\n[[jobs]]\nid = "notes"\ntimes = ["07:30"]\nbrief = "x"\n'


def sources_on(
    folder: Path, jobs: InMemoryJobLedger, service: RunningService | None
) -> WireSources:
    """What a process gives its wires: its stores, and the service when it runs."""
    # The jobs' wire reads only the run ledger, so the rest stand unopened.
    stores = LinkStores(
        log=cast(EventLog, None),
        inbox=cast(Inbox, None),
        outbox=cast(Outbox, None),
        jobs=jobs,
        operations=cast(OperationStore, None),
        connection=cast(sqlite3.Connection, None),
    )
    return WireSources(
        config=service_config(folder),
        settings_file=folder / "made-up.toml",
        folder=folder,
        clock=FakeClock(),
        code_revision="made-up",
        stores=stores,
        configs=InMemoryConfigStore(refused_config),
        rollout=InMemoryRolloutLedger(),
        service=service,
    )


def reader_parts(folder: Path) -> JobsParts:
    return wire_jobs(sources_on(folder, InMemoryJobLedger(), None))


def test_the_reader_s_jobs_are_wired_on_the_run_ledger(tmp_path: Path) -> None:
    # The jobs' wire is one `main` runs, and the only one these stores
    # stand for: the others' stores are not opened here.
    assert wire_jobs in WIRES
    jobs = InMemoryJobLedger()
    found = wired((wire_jobs,), sources_on(tmp_path, jobs, None)).get(JobsParts)
    assert found.ledger is jobs
    assert found.folder == tmp_path


def test_the_reader_reads_the_file_at_each_call(tmp_path: Path) -> None:
    parts = reader_parts(tmp_path)
    assert parts.reading().in_force is None
    (tmp_path / JOBS_FILE).write_text(GOOD)
    in_force = parts.reading().in_force
    assert in_force is not None and [job.id for job in in_force.jobs] == ["notes"]


def test_the_reader_shows_the_last_good_copy_while_the_file_fails(
    tmp_path: Path,
) -> None:
    (tmp_path / JOBS_FILE).write_text(GOOD.replace("07:30", "7.30"))
    (tmp_path / LAST_GOOD_FILE).write_text(GOOD)
    reading = reader_parts(tmp_path).reading()
    assert reading.problem is not None
    assert reading.in_force is not None
    assert reading.in_force.jobs[0].times == ("07:30",)
    # The reader only reads: the copy is not written again.
    assert (tmp_path / LAST_GOOD_FILE).read_text() == GOOD


@dataclass(frozen=True)
class _Service:
    """The running service, as far as the wire reads it."""

    jobs: JobTicker


class _Ticker:
    """The service's ticker, as far as the wire reads it."""

    def __init__(self) -> None:
        self.reading = JobsReading(None, "made up", "c" * 64)


def test_the_service_s_jobs_are_the_ones_its_ticker_holds_now(tmp_path: Path) -> None:
    ticker = _Ticker()
    service = cast(
        RunningService, type("Service", (), {"jobs": cast(JobTicker, ticker)})
    )
    # The file says otherwise: the service's jobs are those its last tick took.
    (tmp_path / JOBS_FILE).write_text(GOOD)
    # Only the jobs' wire is built: the made-up service has nothing else.
    parts = wire_jobs(sources_on(tmp_path, InMemoryJobLedger(), service))
    assert parts.reading().problem == "made up"
    ticker.reading = JobsReading(None, "later", "d" * 64)
    assert parts.reading().problem == "later"

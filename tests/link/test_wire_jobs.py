"""The jobs' parts: the saved jobs and the run ledger, both of the store."""

import asyncio
from pathlib import Path
from typing import cast

from lamplighter.adapters.in_memory import (
    InMemoryConfigStore,
    InMemoryJobLedger,
    InMemoryRolloutLedger,
)
from lamplighter.app.artifact_stores import ArtifactStores
from lamplighter.app.config_record import refused_config
from lamplighter.app.link import JobsParts, LinkStores, OwnParts
from lamplighter.app.link.own_parts import WireSources, wired
from lamplighter.app.link.wire_jobs import wire_jobs
from lamplighter.app.link.wiring import WIRES
from lamplighter.app.service import RunningService
from lamplighter.ports import (
    EventLog,
    Failure,
    Inbox,
    OperationStore,
    Outbox,
)
from scripts.made_up_jobs import write_jobs
from tests.fake_clock import FakeClock
from tests.schedule_kit import job
from tests.service_kit import service_config
from tests.sqlite.helpers import opened

ROLLOUT = InMemoryRolloutLedger()


def sources_on(
    folder: Path, jobs: InMemoryJobLedger, service: RunningService | None
) -> WireSources:
    """What a process gives its wires: its stores, and the service when it runs."""
    # The jobs' wire reads only these two, so the rest stand unopened.
    stores = LinkStores(
        log=cast(EventLog, None),
        inbox=cast(Inbox, None),
        outbox=cast(Outbox, None),
        jobs=jobs,
        operations=cast(OperationStore, None),
        artifacts=cast(ArtifactStores, None),
        connection=opened(folder / "state.db"),
    )
    return WireSources(
        config=service_config(folder),
        settings_file=folder / "made-up.toml",
        folder=folder,
        clock=FakeClock(),
        code_revision="made-up",
        stores=stores,
        configs=InMemoryConfigStore(refused_config),
        rollout=ROLLOUT,
        service=service,
        built=OwnParts(),
    )


def test_the_reader_s_jobs_are_wired_on_the_run_ledger(tmp_path: Path) -> None:
    # The jobs' wire is one `main` runs, and the only one these stores
    # stand for: the others' stores are not opened here.
    assert wire_jobs in WIRES
    jobs = InMemoryJobLedger()
    found = wired((wire_jobs,), sources_on(tmp_path, jobs, None)).get(JobsParts)
    assert found.ledger is jobs
    assert found.folder == tmp_path
    assert found.rollout is ROLLOUT


def test_the_reader_reads_the_saved_jobs_at_each_call(tmp_path: Path) -> None:
    sources = sources_on(tmp_path, InMemoryJobLedger(), None)
    parts = wire_jobs(sources)
    assert asyncio.run(parts.saved.all()) == ()
    # Saved by another program, such as the service, meanwhile.
    write_jobs(tmp_path, (job("notes", times=("07:30",)),))
    saved = asyncio.run(parts.saved.all())
    assert not isinstance(saved, Failure), saved
    assert [each.job.id for each in saved] == ["notes"]
    sources.stores.connection.close()

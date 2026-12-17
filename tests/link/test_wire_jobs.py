"""The jobs' parts are wired in the service and in the reader, on the run ledger."""

from pathlib import Path
from typing import cast

from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.app.config import Config
from lamplighter.app.link import JobsParts, LinkStores
from lamplighter.app.link.own_parts import WireSources, wired
from lamplighter.app.link.wiring import WIRES
from lamplighter.ports import EventLog, Inbox, OperationStore, Outbox
from tests.fake_clock import FakeClock


def reader_sources(jobs: InMemoryJobLedger) -> WireSources:
    """What the reader gives its wires: the stores, and no running service."""
    # The jobs' wire reads only the run ledger, so the rest stand unopened.
    stores = LinkStores(
        log=cast(EventLog, None),
        inbox=cast(Inbox, None),
        outbox=cast(Outbox, None),
        jobs=jobs,
        operations=cast(OperationStore, None),
    )
    return WireSources(
        config=cast(Config, None),
        settings_file=Path("made-up.toml"),
        folder=Path("made-up-store"),
        clock=FakeClock(),
        code_revision="made-up",
        stores=stores,
        service=None,
    )


def test_the_jobs_are_wired_on_the_run_ledger_with_no_service_needed() -> None:
    jobs = InMemoryJobLedger()
    found = wired(WIRES, reader_sources(jobs)).get(JobsParts)
    assert found.ledger is jobs

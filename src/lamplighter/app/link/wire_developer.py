"""The wire of the capability `developer`: what its reads of the record need."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters.memory_files import FileMemoryStore
from lamplighter.app.link.own_parts import WireSources
from lamplighter.app.owner import read_owner
from lamplighter.app.trace_address import trace_url
from lamplighter.ports import (
    ExperimentLedger,
    Failure,
    HealthCheck,
    JobLedger,
    MemoryStore,
    TraceCursor,
)


@dataclass(frozen=True)
class TraceParts:
    """How far spans were sent, and how the trace viewer is asked if it is up.

    `health` gives the check of the viewer at an address, or is None where
    the settings put the trace store off this Mac. `app/main.py` builds
    these for the reader; the service has its own.
    """

    cursor: TraceCursor
    health: Callable[[str], HealthCheck] | None


@dataclass(frozen=True)
class TraceView:
    """The trace store's address as it is now, and its parts.

    `address` gives the address spans go to, on your trace port when you
    set one, as the service sends them.
    """

    address: Callable[[], str]
    parts: TraceParts


@dataclass(frozen=True)
class DeveloperParts:
    """What the day's report counts beside the log, and the book its audit line reads.

    `memory` is the memory store and `jobs` the job ledger. `bench` is the
    bench's book of experiments, or None where the process was given
    none: the day's report then has no line about the audit. `traces`
    finds a run's trace, or is None where the process was given no trace
    parts: every run then has none.
    """

    memory: MemoryStore
    jobs: JobLedger
    bench: ExperimentLedger | None
    traces: TraceView | None = None


def wire_developer(sources: WireSources) -> DeveloperParts:
    """Give the developer's parts, in the service and in the reader alike.

    The service's memory store is the one its runs remember into, and its
    traces are those its own exporter sends. The reader opens the memory
    folder's files to read them, and reads the trace cursor and your
    owner file as they are now.
    """
    service = sources.service
    setting = sources.config.traces.phoenix_url
    if service is None:
        built = sources.built.find(TraceParts)
        return DeveloperParts(
            memory=FileMemoryStore(sources.folder / "memory"),
            jobs=sources.stores.jobs,
            bench=sources.bench_ledger,
            traces=None
            if built is None
            else TraceView(reader_address(setting, sources.folder), built),
        )
    parts = TraceParts(service.parts.cursor, service.parts.phoenix)
    return DeveloperParts(
        memory=service.opened.stores.memory,
        jobs=sources.stores.jobs,
        bench=sources.bench_ledger,
        traces=TraceView(
            lambda: trace_url(setting, service.settings.get().trace_port), parts
        ),
    )


def reader_address(setting: str, folder: Path) -> Callable[[], str]:
    """Give the trace store's address as your owner file in `folder` sets it now.

    The reader holds nothing of the file, so it is read at each use. A
    file that does not read sets no port, as at the service's start.
    """

    def address() -> str:
        owner = read_owner(folder)
        port = None if isinstance(owner, Failure) else owner.trace_port
        return trace_url(setting, port)

    return address

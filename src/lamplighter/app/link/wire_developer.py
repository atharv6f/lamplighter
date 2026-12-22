"""The wire of the capability `developer`: what its reads of the record need."""

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters import FileBlobStore
from lamplighter.adapters.memory_files import FileMemoryStore
from lamplighter.app.config import Config
from lamplighter.app.launch_agents import LaunchAgents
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
class MachineryParts:
    """What the machinery's page reads beside the log.

    `connection` is the store's database, `folder` its folder and `blobs`
    the saved bodies, whose sizes it reads. `agents` asks launchd about
    the programs it runs, or is None where the process was given no way
    to: then none is listed.
    `local_model` is the model id of the first model in the settings that
    runs on this Mac, or None with none.
    """

    connection: sqlite3.Connection
    folder: Path
    blobs: FileBlobStore
    agents: LaunchAgents | None
    local_model: str | None


@dataclass(frozen=True)
class DeveloperParts:
    """What the day's report counts beside the log, and the book its audit line reads.

    `memory` is the memory store and `jobs` the job ledger. `bench` is the
    bench's book of experiments, or None where the process was given
    none: the day's report then has no line about the audit. `traces`
    finds a run's trace, or is None where the process was given no trace
    parts: every run then has none. `machinery` is what the machinery's
    page reads, or None where the process has no store's database, as in
    a test: the page then has no sizes and no programs.
    """

    memory: MemoryStore
    jobs: JobLedger
    bench: ExperimentLedger | None
    traces: TraceView | None = None
    machinery: MachineryParts | None = None


def wire_developer(sources: WireSources) -> DeveloperParts:
    """Give the developer's parts, in the service and in the reader alike.

    The service's memory store is the one its runs remember into, and its
    traces are those its own exporter sends. The reader opens the memory
    folder's files to read them, and reads the trace cursor and your
    owner file as they are now.
    """
    service = sources.service
    setting = sources.config.traces.phoenix_url
    machinery = MachineryParts(
        connection=sources.stores.connection,
        folder=sources.folder,
        blobs=FileBlobStore(
            sources.folder / "blobs", sources.clock, sources.config.store.max_blob_bytes
        ),
        agents=sources.built.find(LaunchAgents),
        local_model=_local_model(sources.config),
    )
    if service is None:
        built = sources.built.find(TraceParts)
        return DeveloperParts(
            memory=FileMemoryStore(sources.folder / "memory"),
            jobs=sources.stores.jobs,
            bench=sources.bench_ledger,
            traces=None
            if built is None
            else TraceView(reader_address(setting, sources.folder), built),
            machinery=machinery,
        )
    parts = TraceParts(service.parts.cursor, service.parts.phoenix)
    return DeveloperParts(
        memory=service.opened.stores.memory,
        jobs=sources.stores.jobs,
        bench=sources.bench_ledger,
        traces=TraceView(
            lambda: trace_url(setting, service.settings.get().trace_port), parts
        ),
        machinery=machinery,
    )


def _local_model(config: Config) -> str | None:
    # The model a reply saves as its `model`, of the first entry that stays
    # on this Mac: the one the machinery's page times.
    here = (entry for entry in config.models if entry.profile.stays_on_mac)
    first = next(here, None)
    return None if first is None else first.profile.model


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

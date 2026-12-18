"""The wire of the capability `developer`: what its reads of the record need."""

from dataclasses import dataclass

from lamplighter.adapters.memory_files import FileMemoryStore
from lamplighter.app.link.own_parts import WireSources
from lamplighter.ports import ExperimentLedger, JobLedger, MemoryStore


@dataclass(frozen=True)
class DeveloperParts:
    """What the day's report counts beside the log, and the book its audit line reads.

    `memory` is the memory store and `jobs` the job ledger. `bench` is the
    bench's book of experiments, or None where the process was given
    none: the day's report then has no line about the audit.
    """

    memory: MemoryStore
    jobs: JobLedger
    bench: ExperimentLedger | None


def wire_developer(sources: WireSources) -> DeveloperParts:
    """Give the developer's parts, in the service and in the reader alike.

    The service's memory store is the one its runs remember into. The
    reader opens the memory folder's files to read them.
    """
    memory = (
        FileMemoryStore(sources.folder / "memory")
        if sources.service is None
        else sources.service.opened.stores.memory
    )
    return DeveloperParts(
        memory=memory, jobs=sources.stores.jobs, bench=sources.bench_ledger
    )

"""Each capability's own parts, which its handlers find by type, and how they are wired.

A capability's handlers need parts the link's own context does not hold:
its store, its file's path, a part of the running service. Each capability
writes a frozen record of its parts and a wire that builds it from what
the process holds, in its own `wire_<capability>.py`. The wires are listed
once, in `wiring.py`, and the service and the reader each run them all
when they build the link, so a capability adds nothing to either. A part
that needs an adapter the process does not hold is built by `app/main.py`,
the only place that builds adapters, and handed to the wires as `built`.
"""

import sqlite3
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from lamplighter.app.artifact_stores import ArtifactStores
from lamplighter.app.config import Config
from lamplighter.ports import (
    Clock,
    ConfigStore,
    EventLog,
    ExperimentLedger,
    Inbox,
    JobLedger,
    OperationStore,
    Outbox,
    RolloutLedger,
)

if TYPE_CHECKING:
    # Only for the type: the service builds the link, so it imports this.
    from lamplighter.app.model_compare import CompareParts
    from lamplighter.app.service import RunningService


class OwnParts:
    """The parts the capabilities wired, one of each type, found by their type.

    `get(kind)` gives the part of type `kind`. A handler asks only for its
    own capability's parts, which its wire gives wherever it is offered,
    so asking for a part no wire gave is a bug, and raises `LookupError`.
    `find(kind)` gives None there instead. Marks and attention sources use
    it, as they run on every link, a test's included, whether or not their
    capability's wire gave parts there: with none, they read as empty.
    Two parts of one type are a bug, as `get` could give only one.
    """

    def __init__(self, parts: Iterable[object] = ()) -> None:
        """Hold `parts`, each under its own type."""
        held: dict[type, object] = {}
        for part in parts:
            kind = type(part)
            if kind in held:
                raise ValueError(f"two parts of type {kind.__name__} were wired")
            held[kind] = part
        self._parts = held

    def get[T](self, kind: type[T]) -> T:
        """Give the part of type `kind`."""
        part = self.find(kind)
        if part is None:
            raise LookupError(f"no part of type {kind.__name__} was wired")
        return part

    def find[T](self, kind: type[T]) -> T | None:
        """Give the part of type `kind`, or None where no wire gave one."""
        part = self._parts.get(kind)
        return part if isinstance(part, kind) else None


@dataclass(frozen=True)
class LinkStores:
    """The stores both the service and the reader open, all on the store's database.

    In the reader they are on a connection that only reads, so a write
    there fails as a store's failure. `connection` is that database, for
    a store a capability reads through its own adapter, such as the
    folders.
    """

    log: EventLog
    inbox: Inbox
    outbox: Outbox
    jobs: JobLedger
    operations: OperationStore
    artifacts: ArtifactStores
    connection: sqlite3.Connection


@dataclass(frozen=True)
class WireSources:
    """What a wire may build its capability's parts from.

    `config` is the settings the process started with, read from
    `settings_file`, and `folder` the store's folder. `code_revision` is
    the code the process runs. `configs` is the store of configs and
    `rollout` the rollout ledger, both files in the store's folder.
    `service` is what only the running service has, and None in the
    reader, which serves reads alone while the service is down. `built`
    holds the parts `app/main.py` built for the capabilities, found by
    type: a wire uses `built.find`, as a process may build none.
    `bench_ledger` is the bench's book of experiments, in the bench's
    folder, or None where none is given. `compare` is what a comparison of
    models runs on, which only the service is given.
    """

    config: Config
    settings_file: Path
    folder: Path
    clock: Clock
    code_revision: str
    stores: LinkStores
    configs: ConfigStore
    rollout: RolloutLedger
    service: "RunningService | None"
    built: OwnParts = field(default_factory=OwnParts)
    bench_ledger: ExperimentLedger | None = None
    compare: "CompareParts | None" = None


# A capability's wire: its parts, or None where it cannot serve, such as
# a capability that needs the running service, in the reader.
type Wire = Callable[[WireSources], object | None]


@dataclass(frozen=True)
class LinkWiring:
    """The wires a process runs as it builds the link, and the settings file it read.

    `built` holds the parts `app/main.py` built for the wires to use.
    `bench_ledger` is the bench's book of experiments, which the service
    gives its wires, or None where none is given. `compare` is what a
    comparison of models runs on, or None where none is given.
    """

    settings_file: Path
    wires: Sequence[Wire]
    built: OwnParts = field(default_factory=OwnParts)
    bench_ledger: ExperimentLedger | None = None
    compare: "CompareParts | None" = None


def wired(wires: Sequence[Wire], sources: WireSources) -> OwnParts:
    """Run each wire on `sources`, and hold the parts each gave."""
    return OwnParts(part for wire in wires if (part := wire(sources)) is not None)

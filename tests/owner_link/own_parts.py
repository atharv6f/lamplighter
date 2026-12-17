"""Each built capability's own parts on the tests' link, one line each.

A capability whose handlers read parts of their own adds a line here that
builds them on the test link's stores in memory, so the laws that call
every built handler, in safe mode too, find them.
"""

from collections.abc import Callable
from pathlib import Path

from lamplighter.adapters import CountingIds
from lamplighter.adapters.in_memory import InMemoryLedger, InMemoryRolloutLedger
from lamplighter.app.link import JobsParts, OwnParts
from lamplighter.app.link.audit_parts import AuditParts, LabelGiving
from lamplighter.app.link.wire_repos import RepoParts
from lamplighter.core import NO_JOBS, Held
from tests.loop_kit import Loop
from tests.schedule_kit import RUN_LIMITS


def repo_parts(loop: Loop) -> RepoParts:
    """Give the repositories' parts on a settings file that is not there.

    A look reads no file, and a save or a removal is refused as one of a
    file that cannot be read. `tests/link/test_repos.py` writes real files.
    """
    del loop
    return RepoParts(Path("/made-up/settings.toml"), Held(None))


TEST_WIRES: tuple[Callable[[Loop], object], ...] = (
    # An empty book of labels. A label is written only for a run that
    # ended, which no law's made-up run id names.
    lambda loop: AuditParts(InMemoryLedger(), loop.log, Path("made-up-store")),
    lambda loop: LabelGiving(loop.ledger, CountingIds("label"), "made-up-revision"),
    # No jobs file, and a store folder with no checks in it.
    lambda loop: JobsParts(
        ledger=loop.jobs,
        reading=lambda: NO_JOBS,
        folder=Path("made-up-store"),
        limits=RUN_LIMITS,
        rollout=InMemoryRolloutLedger(),
    ),
    repo_parts,
)


def own_parts_on(loop: Loop) -> OwnParts:
    """Give every capability's parts, built on `loop`'s stores."""
    return OwnParts(wire(loop) for wire in TEST_WIRES)

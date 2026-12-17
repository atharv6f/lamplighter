"""Each built capability's own parts on the tests' link, one line each.

A capability whose handlers read parts of their own adds a line here that
builds them on the test link's stores in memory, so the laws that call
every built handler, in safe mode too, find them.
"""

from collections.abc import Callable
from pathlib import Path

from lamplighter.adapters.in_memory import InMemoryRolloutLedger
from lamplighter.app.link import JobsParts, OwnParts
from lamplighter.core import NO_JOBS
from tests.loop_kit import Loop
from tests.schedule_kit import RUN_LIMITS

TEST_WIRES: tuple[Callable[[Loop], object], ...] = (
    # No jobs file, and a store folder with no checks in it.
    lambda loop: JobsParts(
        ledger=loop.jobs,
        reading=lambda: NO_JOBS,
        folder=Path("made-up-store"),
        limits=RUN_LIMITS,
        rollout=InMemoryRolloutLedger(),
    ),
)


def own_parts_on(loop: Loop) -> OwnParts:
    """Give every capability's parts, built on `loop`'s stores."""
    return OwnParts(wire(loop) for wire in TEST_WIRES)

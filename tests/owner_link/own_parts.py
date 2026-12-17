"""Each built capability's own parts on the tests' link, one line each.

A capability whose handlers read parts of their own adds a line here that
builds them on the test link's stores in memory, so the laws that call
every built handler, in safe mode too, find them.
"""

from collections.abc import Callable
from pathlib import Path

from lamplighter.app.link import OwnParts
from lamplighter.app.link.wire_memory import MemoryParts
from lamplighter.app.link.wire_memory_test import RESULT_FILE, MemoryTestParts
from lamplighter.core.link import FactUses
from lamplighter.ports import Failure, JsonObject
from tests.loop_kit import Loop


def _memory(loop: Loop) -> MemoryParts:
    # The laws read what the store holds; the record of changes has its
    # own tests (`tests/link/test_memory_acts.py`), so here it keeps nothing.
    return MemoryParts(
        loop.memory, _kept_nowhere, lambda _text: None, FactUses(loop.log)
    )


def _memory_test(loop: Loop) -> MemoryTestParts:
    # No test runs on this link, so its last result is a file never made.
    del loop
    return MemoryTestParts(Path("/var/empty") / RESULT_FILE, None)


def _kept_nowhere(line: JsonObject) -> None | Failure:
    return None


TEST_WIRES: tuple[Callable[[Loop], object], ...] = (_memory, _memory_test)


def own_parts_on(loop: Loop) -> OwnParts:
    """Give every capability's parts, built on `loop`'s stores."""
    return OwnParts(wire(loop) for wire in TEST_WIRES)

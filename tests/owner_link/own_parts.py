"""Each built capability's own parts on the tests' link, one line each.

A capability whose handlers read parts of their own adds a line here that
builds them on the test link's stores in memory, so the laws that call
every built handler, in safe mode too, find them.
"""

from collections.abc import Callable

from lamplighter.app.link import OwnParts
from tests.link.version_kit import (
    bench_on,
    models_on,
    privacy_on,
    usage_on,
    version_on,
)
from tests.loop_kit import Loop

TEST_WIRES: tuple[Callable[[Loop], object], ...] = (
    version_on,
    models_on,
    usage_on,
    privacy_on,
    bench_on,
)


def own_parts_on(loop: Loop) -> OwnParts:
    """Give every capability's parts, built on `loop`'s stores."""
    return OwnParts(wire(loop) for wire in TEST_WIRES)

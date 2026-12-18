"""Each built capability's own parts on the tests' link, one line each.

A capability whose handlers read parts of their own adds a line here that
builds them on the test link's stores in memory, so the laws that call
every built handler, in safe mode too, find them.
"""

from collections.abc import Callable

from lamplighter.app.link import OwnParts
from tests.loop_kit import Loop
from tests.owner_link.no_exports import manage_sessions_parts
from tests.owner_link.no_folders import folder_parts
from tests.owner_link.no_phone import reply_place_parts
from tests.owner_link.no_search import search_parts
from tests.owner_link.not_safe import safe_mode_parts

TEST_WIRES: tuple[Callable[[Loop], object], ...] = (
    folder_parts,
    reply_place_parts,
    safe_mode_parts,
    search_parts,
    manage_sessions_parts,
)


def own_parts_on(loop: Loop) -> OwnParts:
    """Give every capability's parts, built on `loop`'s stores."""
    return OwnParts(wire(loop) for wire in TEST_WIRES)

"""Each built capability's own parts on the tests' link, one line each.

A capability whose handlers read parts of their own adds a line here that
builds them on the test link's stores in memory, so the laws that call
every built handler, in safe mode too, find them.
"""

from collections.abc import Callable
from pathlib import Path

from lamplighter.adapters import CountingIds
from lamplighter.app.link import OwnParts
from lamplighter.app.link.wire_improvement import (
    ImprovementParts,
    LoopRead,
    OwnFolder,
)
from lamplighter.app.link.wire_repos import RepoParts
from lamplighter.core import Held
from lamplighter.ports import Failure
from tests.loop_kit import Loop


def repo_parts(loop: Loop) -> RepoParts:
    """Give the repositories' parts on a settings file that is not there.

    A look reads no file, and a save or a removal is refused as one of a
    file that cannot be read. `tests/link/test_repos.py` writes real files.
    """
    del loop
    return RepoParts(Path("/made-up/settings.toml"), Held(None))


def improvement_parts(loop: Loop) -> ImprovementParts:
    """Give the improvement calls' parts on a bench that cannot be built.

    Each call is refused as one whose bench does not read.
    `tests/link/test_improvement.py` builds a made-up bench.
    """
    del loop
    gone = Failure(
        kind="invalid_input",
        effect="none",
        message="The made-up bench settings do not read.",
        source="bench_settings",
    )
    return parts_reading(lambda: gone)


def parts_reading(read: Callable[[], LoopRead | Failure]) -> ImprovementParts:
    """Give the improvement calls' parts on `read`, with a made-up folder of yours.

    For a loop whose reads give a failure, so no move writes the folder.
    """
    folder = OwnFolder(Path("/made-up/own"), Path("/made-up/folder_written"))
    return ImprovementParts(read, folder, CountingIds("loop"), "1" * 40)


TEST_WIRES: tuple[Callable[[Loop], object], ...] = (improvement_parts, repo_parts)


def own_parts_on(loop: Loop) -> OwnParts:
    """Give every capability's parts, built on `loop`'s stores."""
    return OwnParts(wire(loop) for wire in TEST_WIRES)

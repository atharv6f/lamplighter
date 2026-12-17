"""Each built capability's own parts on the tests' link, one line each.

A capability whose handlers read parts of their own adds a line here that
builds them on the test link's stores in memory, so the laws that call
every built handler, in safe mode too, find them.
"""

from collections.abc import Callable
from pathlib import Path

from lamplighter.app.link import OwnParts
from lamplighter.app.link.wire_improvement import ImprovementParts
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
    return ImprovementParts(lambda: gone)


TEST_WIRES: tuple[Callable[[Loop], object], ...] = (improvement_parts, repo_parts)


def own_parts_on(loop: Loop) -> OwnParts:
    """Give every capability's parts, built on `loop`'s stores."""
    return OwnParts(wire(loop) for wire in TEST_WIRES)

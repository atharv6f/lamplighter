"""Each built capability's own parts on the tests' link, one line each.

A capability whose handlers read parts of their own adds a line here that
builds them on the test link's stores in memory, so the laws that call
every built handler, in safe mode too, find them.
"""

from collections.abc import Callable
from pathlib import Path
from typing import TextIO

from lamplighter.adapters import CountingIds, FakeSecrets
from lamplighter.adapters.in_memory import InMemoryConfigStore, InMemoryRolloutLedger
from lamplighter.app.bench_settings import ROLLOUT_RULE
from lamplighter.app.code_revision import REPO_ROOT
from lamplighter.app.config_record import refused_config
from lamplighter.app.link import OwnParts
from lamplighter.app.link.wire_improvement import (
    ImprovementParts,
    LoopRead,
    OwnFolder,
)
from lamplighter.app.link.wire_repos import RepoParts
from lamplighter.app.link.wire_sites import SignInsKept, SiteParts
from lamplighter.app.loop_parts import LoopParts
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
    """Give the improvement calls' parts on an empty loop in memory.

    Every read answers: no config in use and no candidate. The settings
    file is the checkout's own, which a read only reads; the laws run no
    act. `tests/link/test_improvement.py` builds a made-up bench.
    """

    def read() -> LoopRead:
        return LoopRead(
            rollout=InMemoryRolloutLedger(),
            configs=InMemoryConfigStore(refused_config),
            ledger=None,
            rule_file=REPO_ROOT / ROLLOUT_RULE,
            settings_file=REPO_ROOT / "lamplighter.toml",
            clock=loop.clock,
        )

    return parts_reading(read)


def parts_reading(read: Callable[[], LoopRead | Failure]) -> ImprovementParts:
    """Give the improvement calls' parts on `read`, with a made-up folder of yours.

    For a loop on which no move is made, so none writes the folder.
    """
    folder = OwnFolder(Path("/made-up/own"), Path("/made-up/folder_written"))
    return ImprovementParts(read, folder, CountingIds("loop"), no_try, "1" * 40)


def no_try(out: TextIO, stop_asked: Callable[[], bool]) -> LoopParts | Failure:
    """Refuse to build a try, as on a bench whose settings do not read."""
    del out, stop_asked
    return Failure(
        kind="invalid_input",
        effect="none",
        message="The made-up bench settings do not read.",
        source="bench_settings",
    )


def site_parts(loop: Loop) -> SiteParts:
    """Give the sites' parts on settings with no sites, and an empty Keychain.

    `tests/link/test_sites.py` builds made-up sites and sign-ins.
    """
    del loop
    secrets = FakeSecrets({})
    return SiteParts((), secrets, SignInsKept(secrets))


TEST_WIRES: tuple[Callable[[Loop], object], ...] = (
    improvement_parts,
    repo_parts,
    site_parts,
)


def own_parts_on(loop: Loop) -> OwnParts:
    """Give every capability's parts, built on `loop`'s stores."""
    return OwnParts(wire(loop) for wire in TEST_WIRES)

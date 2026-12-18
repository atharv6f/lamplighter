"""Each built capability's own parts on the tests' link, one line each.

A capability whose handlers read parts of their own adds a line here that
builds them on the test link's stores in memory, so the laws that call
every built handler, in safe mode too, find them.
"""

from collections.abc import Callable
from pathlib import Path

from lamplighter.adapters import FakeSecrets
from lamplighter.adapters.redacting import Redaction
from lamplighter.app.link import OwnParts
from lamplighter.app.link.wire_memory import MemoryParts
from lamplighter.app.link.wire_memory_test import RESULT_FILE, MemoryTestParts
from lamplighter.app.link.wire_secrets import SecretsParts
from lamplighter.app.secret_change import SECRET_NAMES
from lamplighter.core import Held
from lamplighter.core.link import FactUses
from lamplighter.ports import Failure, JsonObject, Secret
from lamplighter.ports.owner_records import Secret as SecretRecord
from tests.link.version_kit import (
    bench_on,
    models_on,
    privacy_on,
    usage_on,
    version_on,
)
from tests.loop_kit import Loop
from tests.owner_link.no_exports import manage_sessions_parts
from tests.owner_link.no_folders import folder_parts
from tests.owner_link.no_phone import reply_place_parts
from tests.owner_link.no_search import search_parts
from tests.owner_link.not_safe import safe_mode_parts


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


def _secrets(loop: Loop) -> SecretsParts:
    # An empty made-up Keychain: no secret is set, so none is held, and a
    # scan of the store's folder, which has no database here, is refused.
    del loop
    held: dict[str, Held[Secret | None]] = {
        name: Held(None) for name in ("anthropic", "telegram", "heartbeat")
    }
    return SecretsParts(
        keychain=FakeSecrets({}),
        redaction=Redaction((), lambda _store, _name: None),
        held=held,
        found={name: SecretRecord(name=name, set=False) for name in SECRET_NAMES},
        folder=Path("/var/empty"),
    )


def _kept_nowhere(line: JsonObject) -> None | Failure:
    return None


TEST_WIRES: tuple[Callable[[Loop], object], ...] = (
    version_on,
    models_on,
    usage_on,
    privacy_on,
    bench_on,
    folder_parts,
    reply_place_parts,
    safe_mode_parts,
    search_parts,
    manage_sessions_parts,
    _memory,
    _memory_test,
    _secrets,
)


def own_parts_on(loop: Loop) -> OwnParts:
    """Give every capability's parts, built on `loop`'s stores."""
    return OwnParts(wire(loop) for wire in TEST_WIRES)

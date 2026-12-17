"""The version in use as a test's link holds it: a settings file, stores in memory."""

import asyncio
import tempfile
from pathlib import Path

from lamplighter.adapters import CountingIds
from lamplighter.adapters.in_memory import InMemoryConfigStore, InMemoryRolloutLedger
from lamplighter.app.config import read_place
from lamplighter.app.config_record import refused_config
from lamplighter.app.draft_in_use import VersionStores
from lamplighter.ports import Failure, JsonObject, RolloutRow
from tests.config_kit import settings_file
from tests.fake_clock import FakeClock
from tests.loop_kit import Loop
from tests.settings_text import GOOD

REVISION = "b" * 40


def version_stores(folder: Path, text: str = GOOD) -> VersionStores:
    """Give the settings `text` in `folder`, your own folder beside them, no config."""
    settings = settings_file(folder, text)
    return VersionStores(
        settings=settings,
        own_dir=Path(read_place(settings).own_dir),
        writes_done=folder / "folder_written",
        configs=InMemoryConfigStore(refused_config),
        rollout=InMemoryRolloutLedger(),
        ids=CountingIds("row"),
        clock=FakeClock(),
        revision=REVISION,
    )


def version_on(loop: Loop) -> VersionStores:
    """Give the version's stores for the tests' link, in a folder of its own."""
    del loop
    return version_stores(Path(tempfile.mkdtemp(prefix="version-")))


def stored(stores: VersionStores, record: JsonObject) -> str:
    """Store the record, and give its id."""
    found = asyncio.run(stores.configs.put(record))
    assert isinstance(found, str), found
    return found


def rows_of(stores: VersionStores) -> list[RolloutRow]:
    """Give the rollout's rows, which must be readable."""
    found = asyncio.run(stores.rollout.rows())
    assert not isinstance(found, Failure), found
    return list(found)

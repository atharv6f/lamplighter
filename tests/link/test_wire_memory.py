"""The memory's wire: the running service's own store, and one the reader only reads."""

import asyncio
import dataclasses
import json
from pathlib import Path
from typing import Any, cast
from unittest.mock import patch

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.adapters.memory_files import FileMemoryStore
from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.app import service
from lamplighter.app.config import load_config
from lamplighter.app.link import (
    LinkContext,
    LinkService,
    LinkStores,
    LinkWiring,
    WireSources,
)
from lamplighter.app.link.wire_memory import MemoryParts, wire_memory
from lamplighter.app.link.wiring import WIRES
from lamplighter.app.service import run_service
from lamplighter.ports import Failure, StoredItems
from tests.fake_clock import FakeClock
from tests.memory_kit import item
from tests.owner_link.greeted import HELLO
from tests.service_kit import REVISION, ended, served, stop_politely, until

SETTINGS = Path(__file__).parents[2] / "lamplighter.toml"
FACT = "Sam's made-up cat is called Miso."


def test_the_service_gives_its_own_store_and_records_into_its_folder(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    heard: list[WireSources] = []
    contexts: list[LinkContext] = []

    def heard_memory(sources: WireSources) -> MemoryParts:
        heard.append(sources)
        return wire_memory(sources)

    def linked(context: LinkContext, *rest: Any) -> LinkService:
        contexts.append(context)
        return LinkService(context, *rest)

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, parts))
        socket = made.folder / SOCKET_FILE
        await until(socket.exists, "open its socket")
        client = OwnerSocketClient(socket)
        await client.hello(HELLO)
        await client.close()
        stop_politely()
        return await ended(running)

    wiring = LinkWiring(made.folder / "made-up-settings.toml", (heard_memory,))
    parts = dataclasses.replace(made.parts, wiring=wiring)
    with patch.object(service, "LinkService", linked):
        assert asyncio.run(scene()) == 0
    [sources] = heard
    [context] = contexts
    own = context.own.get(MemoryParts)
    running = sources.service
    assert running is not None
    # The very store the runs remember into, behind its redaction, and its rule.
    assert own.store is running.opened.stores.memory
    assert own.looks_secret is running.opened.stores.looks_secret
    assert own.record({"v": 1, "id": "m-made-up"}) is None
    [line] = (made.folder / "memory" / "changes.jsonl").read_text().splitlines()
    assert json.loads(line) == {"v": 1, "id": "m-made-up"}


def test_the_wires_list_holds_the_memorys() -> None:
    assert wire_memory in WIRES


def _reader_sources(folder: Path) -> WireSources:
    log = InMemoryEventLog({}, 200_000)
    # The memory's wire reads only the log of the stores the reader opens.
    unused = cast(Any, None)
    return WireSources(
        config=load_config(SETTINGS),
        settings_file=SETTINGS,
        folder=folder,
        clock=FakeClock(),
        code_revision=REVISION,
        stores=LinkStores(log, unused, unused, unused, unused, unused),
        configs=unused,
        rollout=unused,
        service=None,
    )


def test_the_reader_reads_the_facts_in_the_stores_folder_and_changes_nothing(
    tmp_path: Path,
) -> None:
    saved = item(text=FACT)
    assert asyncio.run(FileMemoryStore(tmp_path / "memory").put(saved)) is None
    parts = wire_memory(_reader_sources(tmp_path))
    assert isinstance(parts, MemoryParts)
    stored = asyncio.run(parts.store.items())
    assert isinstance(stored, StoredItems) and stored.items == (saved,)
    refused = parts.record({"v": 1})
    assert isinstance(refused, Failure) and refused.kind == "unavailable"
    assert parts.looks_secret(FACT) is not None
    assert not (tmp_path / "memory" / "changes.jsonl").exists()

"""Safe mode through the link: what it keeps needs you, and leaving restarts it."""

import asyncio
import dataclasses
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.app import service
from lamplighter.app.link import LinkContext, LinkService, LinkWiring
from lamplighter.app.link.attention import attention_now
from lamplighter.app.link.safe_mode_messages import SafeModeParts
from lamplighter.app.link.wiring import WIRES
from lamplighter.app.safe_mode import STARTS_FILE
from lamplighter.app.service import EXIT_LEFT_SAFE_MODE, run_service
from lamplighter.ports import Failure
from lamplighter.ports.owner_records import LinkHelloReturns
from tests.account_kit import no_providers
from tests.owner_link.greeted import HELLO
from tests.service_kit import Served, ended, served, stop_politely, until, until_in_time
from tests.test_safe_mode import SAFE_NOTICE, safe_start


def _wired(made: Served, contexts: list[LinkContext]) -> Any:
    # The service with every wire, its link's context kept as it is made.
    wiring = LinkWiring(made.folder / "made-up-settings.toml", WIRES, no_providers())
    made.parts = dataclasses.replace(made.parts, wiring=wiring)

    def linked(context: LinkContext, *rest: Any) -> LinkService:
        contexts.append(context)
        return LinkService(context, *rest)

    return patch.object(service, "LinkService", linked)


async def _greeted(made: Served) -> OwnerSocketClient:
    socket = made.folder / SOCKET_FILE
    await until(socket.exists, "open its socket")
    client = OwnerSocketClient(socket)
    assert isinstance(await client.hello(HELLO), LinkHelloReturns)
    return client


def test_safe_mode_left_empties_the_count_and_ends_for_a_restart(
    short_tmp: Path,
) -> None:
    made = safe_start(short_tmp)
    contexts: list[LinkContext] = []

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client = await _greeted(made)
        [context] = contexts
        parts = context.own.get(SafeModeParts)
        assert parts.safe and not parts.running("sess-made-up")
        assert parts.clear_starts() is None
        parts.end()
        code = await ended(running)
        await client.close()
        return code

    with _wired(made, contexts):
        assert asyncio.run(scene()) == EXIT_LEFT_SAFE_MODE
    assert (made.folder / STARTS_FILE).read_text() == ""


def test_out_of_safe_mode_the_parts_say_so_and_cannot_end_it(
    short_tmp: Path,
) -> None:
    made = served(short_tmp)
    contexts: list[LinkContext] = []

    async def scene() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client = await _greeted(made)
        [context] = contexts
        parts = context.own.get(SafeModeParts)
        assert not parts.safe
        with pytest.raises(ValueError, match="only a service in safe mode"):
            parts.end()
        await client.close()
        stop_politely()
        return await ended(running)

    with _wired(made, contexts):
        assert asyncio.run(scene()) == 0


def test_a_message_safe_mode_keeps_is_on_the_attention_list(short_tmp: Path) -> None:
    made = safe_start(short_tmp)
    contexts: list[LinkContext] = []

    async def scene() -> tuple[list[str], int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client = await _greeted(made)
        [context] = contexts
        made.api.message("Hello.")
        # Safe mode answers a message it keeps with its notice.
        await until_in_time(
            lambda: made.api.sent_texts().count(SAFE_NOTICE) == 2,
            made.clock,
            "keep the message",
        )
        entries = await attention_now(context)
        assert not isinstance(entries, Failure), entries
        await client.close()
        stop_politely()
        return [entry.kind for entry in entries], await ended(running)

    with _wired(made, contexts):
        assert asyncio.run(scene()) == (["kept_message"], 0)

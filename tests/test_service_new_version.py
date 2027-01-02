"""The service's start as a new version of the app, which nothing may slip into."""

import asyncio
import dataclasses
from pathlib import Path

import pytest

from lamplighter.adapters import OwnerSocketClient
from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.app import service
from lamplighter.app.new_version import VersionStart
from lamplighter.app.owner import OWNER_FILE
from lamplighter.app.safe_mode import STARTS_FILE, count_start
from lamplighter.app.service import EXIT_STORE, run_service
from lamplighter.ports import Failure
from lamplighter.ports.owner_link import Refusal
from tests.owner_link.greeted import HELLO
from tests.service_kit import Served, ended, sent_starting, served, stop_politely, until

NOT_KEPT = Failure(kind="unavailable", effect="none", message="made up", source="test")


def on_trial(
    made: Served, answered: asyncio.Event, answer: Failure | None = None
) -> Served:
    """Make this a start of a new version, whose keeping gives `answer` once let."""

    async def keep() -> Failure | None:
        await answered.wait()
        return answer

    version = VersionStart(on_trial=True, keep=keep)
    return dataclasses.replace(
        made, parts=dataclasses.replace(made.parts, version=version)
    )


async def set_zone(client: OwnerSocketClient) -> object:
    """Change a setting, as the app does when you press it."""
    read = await client.read("settings.get", {})
    assert not isinstance(read, Refusal), read
    zone = {"rev": read["rev"], "request_id": "req-1", "zone": "Asia/Kolkata"}
    return await client.act("settings.set", zone)


async def connected(made: Served) -> OwnerSocketClient:
    """Say hello to the service, once it opened its socket."""
    await until((made.folder / SOCKET_FILE).exists, "open its socket")
    client = OwnerSocketClient(made.folder / SOCKET_FILE)
    await client.hello(HELLO)
    return client


def test_a_new_version_takes_and_does_nothing_until_it_is_kept(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service, "listed_capabilities", lambda: ("link", "settings"))

    kept = asyncio.Event()
    made = on_trial(served(short_tmp), kept)

    async def scene() -> None:
        before = (made.folder / OWNER_FILE).read_bytes()
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client = await connected(made)
        made.api.message("Hello.")
        refused = await set_zone(client)
        assert isinstance(refused, Refusal) and refused.reason == "not_ready"
        assert (made.folder / OWNER_FILE).read_bytes() == before
        assert made.model.begun == 0
        kept.set()
        await until(lambda: bool(sent_starting(made.api, "Answer 1.")), "answer")
        assert isinstance(await set_zone(client), dict)
        await client.close()
        stop_politely()
        assert await ended(running) == 0

    asyncio.run(scene())


def test_a_new_version_that_is_not_kept_ends_and_answers_nobody(
    short_tmp: Path,
) -> None:
    kept = asyncio.Event()
    kept.set()
    made = on_trial(served(short_tmp), kept, NOT_KEPT)

    async def scene() -> None:
        made.api.message("Hello.")
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        assert await ended(running) == EXIT_STORE
        assert made.model.begun == 0

    asyncio.run(scene())


def test_the_crashes_of_the_version_before_put_no_new_one_in_safe_mode(
    short_tmp: Path,
) -> None:
    kept = asyncio.Event()
    kept.set()
    made = on_trial(served(short_tmp), kept)

    async def scene() -> None:
        for pid in range(1, 6):
            count_start(made.folder, made.clock.now(), pid)
        made.api.message("Hello.")
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        # Safe mode answers no message.
        await until(lambda: bool(sent_starting(made.api, "Answer 1.")), "answer")
        assert (made.folder / STARTS_FILE).read_bytes() == b""
        stop_politely()
        assert await ended(running) == 0

    asyncio.run(scene())

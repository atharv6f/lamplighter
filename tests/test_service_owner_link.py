"""The running service serves the owner link on its socket, and ends on its faults."""

import asyncio
import time
from pathlib import Path

import pytest

from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.adapters.socket_terminal import SOCKET_FILE
from lamplighter.app import service
from lamplighter.app.service import EXIT_STORE, run_service
from lamplighter.app.worker_lanes import WorkerLanes
from lamplighter.ports import Failure, owner_wire
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    LinkHelloReturns,
    OwnerFacts,
    StatusGetReturns,
)
from tests.owner_link.greeted import HELLO
from tests.service_kit import (
    REAL_BOUND_S,
    REVISION,
    ZONE,
    Served,
    ended,
    served,
    stop_politely,
    until,
)
from tests.test_safe_mode import safe_start


async def _status(client: OwnerSocketClient) -> StatusGetReturns:
    found = await client.read("status.get", {})
    assert not isinstance(found, Refusal), found
    status = owner_wire.read_result(StatusGetReturns, found)
    assert isinstance(status, StatusGetReturns), status
    return status


async def _until_state(client: OwnerSocketClient, state: str) -> list[str]:
    # The states seen until `state`, within the kit's real-time bound.
    seen: list[str] = []
    deadline = time.monotonic() + REAL_BOUND_S
    while not seen or seen[-1] != state:
        if time.monotonic() > deadline:
            raise AssertionError(f"the status never said {state}, only {seen}")
        seen.append((await _status(client)).status.state)
    return seen


def _held_reading(monkeypatch: pytest.MonkeyPatch) -> asyncio.Event:
    # Holds the noting of the runs a kill left open until the event is set.
    noted = WorkerLanes.mark_unfinished
    go_on = asyncio.Event()

    async def held(lanes: WorkerLanes) -> Failure | None:
        await go_on.wait()
        return await noted(lanes)

    monkeypatch.setattr(WorkerLanes, "mark_unfinished", held)
    return go_on


async def _failed_status(*_: object) -> Failure:
    return Failure(kind="unavailable", effect="none", message="made up", source="test")


async def _hello(made: Served) -> tuple[OwnerSocketClient, LinkHelloReturns]:
    socket = made.folder / SOCKET_FILE
    await until(socket.exists, "open its socket")
    client = OwnerSocketClient(socket)
    hello = await client.hello(HELLO)
    assert isinstance(hello, LinkHelloReturns), hello
    return client, hello


def test_the_service_says_hello_serves_its_status_and_a_bad_call_ends_nothing(
    short_tmp: Path,
) -> None:
    async def scene(made: Served) -> tuple[LinkHelloReturns, list[str], int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client, hello = await _hello(made)
        refused = await client.read("made_up.call", {})
        assert isinstance(refused, Refusal) and refused.reason == "not_offered"
        states = await _until_state(client, "serving")
        await client.close()
        stop_politely()
        return hello, states, await ended(running)

    hello, states, code = asyncio.run(scene(served(short_tmp)))
    assert code == 0
    assert hello.role == "service"
    assert hello.capabilities == ("link",)
    assert hello.owner == OwnerFacts(zone=ZONE, phone_paired=True)
    assert hello.code_revision == REVISION
    assert set(states) <= {"reading", "serving"}


def test_with_no_owner_file_no_zone_and_no_phone_are_named(short_tmp: Path) -> None:
    async def scene(made: Served) -> tuple[LinkHelloReturns, int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client, hello = await _hello(made)
        await client.close()
        stop_politely()
        return hello, await ended(running)

    hello, code = asyncio.run(scene(served(short_tmp, paired=False)))
    assert code == 0
    assert hello.owner == OwnerFacts(zone=None, phone_paired=False)


def test_in_safe_mode_the_status_says_so(short_tmp: Path) -> None:
    async def scene(made: Served) -> tuple[StatusGetReturns, int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client, _ = await _hello(made)
        status = await _status(client)
        await client.close()
        stop_politely()
        return status, await ended(running)

    status, code = asyncio.run(scene(safe_start(short_tmp)))
    assert code == 0
    assert status.status.state == "safe_mode"
    assert status.status.safe_mode is not None


def test_a_store_that_fails_under_the_link_ends_the_service_with_74(
    short_tmp: Path,
) -> None:
    async def scene(made: Served) -> tuple[object, int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client, _ = await _hello(made)
        # Safe mode reads the inbox for the messages it keeps.
        made.inboxes[0].failing = True
        refused = await client.read("status.get", {})
        return refused, await ended(running)

    refused, code = asyncio.run(scene(safe_start(short_tmp)))
    assert isinstance(refused, Refusal)
    assert (refused.kind, refused.reason) == ("fatal", "service_fault")
    assert "made up" not in refused.message.text
    assert code == EXIT_STORE


def test_while_the_runs_a_kill_left_open_are_read_the_status_says_reading(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def scene(made: Served) -> tuple[str, list[str], int]:
        go_on = _held_reading(monkeypatch)
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client, _ = await _hello(made)
        reading = (await _status(client)).status.state
        go_on.set()
        states = await _until_state(client, "serving")
        await client.close()
        stop_politely()
        return reading, states, await ended(running)

    reading, states, code = asyncio.run(scene(served(short_tmp)))
    assert code == 0
    assert reading == "reading"
    assert set(states) <= {"reading", "serving"}


def test_a_fault_while_reading_ends_the_service_before_any_lane_starts(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    intakes: list[object] = []

    async def no_intake(intake: object) -> None:
        intakes.append(intake)

    monkeypatch.setattr(service, "run_chat_intake", no_intake)

    async def scene(made: Served) -> tuple[object, int]:
        go_on = _held_reading(monkeypatch)
        monkeypatch.setattr(service, "link_status", _failed_status)
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client, _ = await _hello(made)
        refused = await client.read("status.get", {})
        go_on.set()
        return refused, await ended(running)

    refused, code = asyncio.run(scene(served(short_tmp)))
    assert isinstance(refused, Refusal) and refused.reason == "service_fault"
    assert code == EXIT_STORE
    assert intakes == []


def test_a_fault_under_the_link_while_serving_ends_the_service_with_74(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def scene(made: Served) -> tuple[object, int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client, _ = await _hello(made)
        await _until_state(client, "serving")
        # The intake's first call shows the lanes run.
        await until(lambda: bool(made.api.calls), "start its intake")
        monkeypatch.setattr(service, "link_status", _failed_status)
        refused = await client.read("status.get", {})
        return refused, await ended(running)

    refused, code = asyncio.run(scene(served(short_tmp)))
    assert isinstance(refused, Refusal)
    assert (refused.kind, refused.reason) == ("fatal", "service_fault")
    assert code == EXIT_STORE

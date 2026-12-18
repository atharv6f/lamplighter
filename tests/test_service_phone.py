"""The running service pairs a phone from the app, with no restart."""

import asyncio
import dataclasses
from pathlib import Path

import httpx
import pytest

from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.app import service
from lamplighter.app.link import LinkWiring
from lamplighter.app.link.wire_phone import wire_phone
from lamplighter.app.owner import Owner, read_owner
from lamplighter.app.phone_pairing import PAIRED_LINE, PAIRING_OPEN_S
from lamplighter.app.service import run_service
from lamplighter.ports import owner_wire
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal, Watch
from lamplighter.ports.owner_records import (
    LinkHelloReturns,
    Phone,
    PhoneGetReturns,
    PhonePairReturns,
    StatusSignal,
    WatchSignalParams,
)
from tests.fake_bot_api import STRANGER_ID, FakeBotApi
from tests.owner_link.greeted import HELLO
from tests.service_kit import (
    REAL_BOUND_S,
    ZONE,
    Served,
    ended,
    sent_starting,
    served,
    stop_politely,
    until,
    until_in_time,
)

# A made-up account, not the one the kit pairs by default.
PHONE_ID = 5_550_321


class _CountedTransport(httpx.MockTransport):
    """The fake Bot API's transport, counting the clients closed on it."""

    def __init__(self, api: FakeBotApi) -> None:
        super().__init__(api.transport.handle_async_request)
        self.closed = 0

    async def aclose(self) -> None:
        self.closed += 1


def _offer_phone(monkeypatch: pytest.MonkeyPatch) -> None:
    # The phone is built but not listed until the settings are, so the
    # link offers it here as a client of a later service would see it.
    def offered() -> tuple[str, ...]:
        return ("link", "watch", "phone")

    monkeypatch.setattr(service, "listed_capabilities", offered)


async def _hello(made: Served) -> OwnerSocketClient:
    socket = made.folder / SOCKET_FILE
    await until(socket.exists, "open its socket")
    client = OwnerSocketClient(socket)
    hello = await client.hello(HELLO)
    assert isinstance(hello, LinkHelloReturns), hello
    return client


async def _phone(client: OwnerSocketClient) -> Phone:
    found = await client.read("phone.get", {})
    assert not isinstance(found, Refusal), found
    read = owner_wire.read_result(PhoneGetReturns, found)
    assert isinstance(read, PhoneGetReturns), read
    return read.phone


async def _paired_from_app(client: OwnerSocketClient) -> Phone:
    # Asked, challenged, and confirmed with Touch ID, as the app does.
    params: JsonObject = {"request_id": "req-pair"}
    asked = await client.act("phone.pair", params)
    assert isinstance(asked, Refusal) and asked.challenge is not None, asked
    assert asked.challenge.level == "strong"
    proof: JsonObject = {"kind": "presence", "by": "touch_id"}
    confirm: JsonObject = {"challenge": asked.challenge.id, "proof": proof}
    done = await client.act("phone.pair", {**params, "confirm": confirm})
    assert not isinstance(done, Refusal), done
    opened = owner_wire.read_result(PhonePairReturns, done)
    assert isinstance(opened, PhonePairReturns), opened
    return opened.phone


async def _phone_set_up_heard(watch: Watch) -> None:
    # Within the kit's real-time bound; other messages pass by.
    async with asyncio.timeout(REAL_BOUND_S):
        while True:
            message = await watch.stream.next()
            assert message is not None, "the stream ended"
            if (
                isinstance(message, WatchSignalParams)
                and isinstance(message.signal, StatusSignal)
                and message.signal.status.phone.set_up
            ):
                return


def test_a_watch_hears_the_status_say_paired_with_no_tick(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _offer_phone(monkeypatch)

    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        watcher = await _hello(made)
        watch = await watcher.watch(None)
        assert isinstance(watch, Watch), watch
        assert not watch.snapshot.status.phone.set_up
        client = await _hello(made)
        opened = await _paired_from_app(client)
        assert opened.pairing_code is not None
        made.api.message(opened.pairing_code, sender=PHONE_ID)
        # The clock never moves, so no tick tells it: the pairing does.
        await _phone_set_up_heard(watch)
        await client.close()
        await watcher.close()
        stop_politely()
        return await ended(running)

    made = served(short_tmp, paired=False)
    wiring = LinkWiring(made.folder / "settings.toml", (wire_phone,))
    made.parts = dataclasses.replace(made.parts, wiring=wiring)
    assert asyncio.run(scene(made)) == 0


def test_a_pairing_no_code_came_for_ends_and_the_service_reads_telegram_no_more(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _offer_phone(monkeypatch)

    async def scene(made: Served, counted: _CountedTransport) -> Phone:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client = await _hello(made)
        await _paired_from_app(client)
        # The channel that waited for the code is closed at the first tick
        # past the pairing's end.
        await until_in_time(lambda: counted.closed == 1, made.clock, "end the pairing")
        ended_pairing = await _phone(client)
        await client.close()
        stop_politely()
        assert await ended(running) == 0
        return ended_pairing

    made = served(short_tmp, paired=False)
    wiring = LinkWiring(made.folder / "settings.toml", (wire_phone,))
    made.parts = dataclasses.replace(made.parts, wiring=wiring)
    counted = _CountedTransport(made.api)
    made.api.transport = counted
    started = made.clock.monotonic()
    after = asyncio.run(scene(made, counted))
    assert made.clock.monotonic() - started >= PAIRING_OPEN_S
    assert not after.paired and after.pairing_code is None
    assert made.api.sent_texts() == []


def test_a_pairing_opened_from_the_app_pairs_the_account_that_sends_its_code(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _offer_phone(monkeypatch)

    async def scene(made: Served) -> tuple[Phone, Phone, Phone, int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client = await _hello(made)
        before = await _phone(client)
        opened = await _paired_from_app(client)
        assert opened.pairing_code is not None
        # A stranger's wrong guess is dropped; the code itself pairs.
        made.api.message("000000", sender=STRANGER_ID)
        made.api.message(opened.pairing_code, sender=PHONE_ID)
        await until_in_time(
            lambda: bool(sent_starting(made.api, PAIRED_LINE)), made.clock, "pair"
        )
        # The paired account's next message is yours, answered on the phone.
        made.api.message("Hello there", sender=PHONE_ID)
        await until_in_time(
            lambda: bool(sent_starting(made.api, "Answer 1.")),
            made.clock,
            "answer the phone",
        )
        after = await _phone(client)
        await client.close()
        stop_politely()
        return before, opened, after, await ended(running)

    made = served(short_tmp, paired=False)
    wiring = LinkWiring(made.folder / "settings.toml", (wire_phone,))
    made.parts = dataclasses.replace(made.parts, wiring=wiring)
    counted = _CountedTransport(made.api)
    made.api.transport = counted
    before, opened, after, code = asyncio.run(scene(made))
    # The channel that waited for the code, and the phone's, both closed.
    assert counted.closed == 2
    assert code == 0
    assert (before.paired, before.token_set, before.pairing_code) == (
        False,
        True,
        None,
    )
    assert not opened.paired and opened.pairing_ends is not None
    assert after.paired and after.since is not None and after.pairing_code is None
    owner = read_owner(made.folder)
    assert isinstance(owner, Owner) and owner.telegram_user_id == PHONE_ID
    # The code went to the pairing alone, never to the model as a message.
    asked = [repr(request) for request in made.model.requests]
    assert asked and "Hello there" in asked[0]
    code_sent = opened.pairing_code
    assert code_sent is not None
    assert not any(code_sent in each for each in asked)
    sends = made.api.calls_of("sendMessage")
    assert {call.body["chat_id"] for call in sends} == {PHONE_ID}


def test_an_unpairing_from_the_app_stops_reading_the_phone_with_no_restart(
    short_tmp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _offer_phone(monkeypatch)

    async def unpaired(client: OwnerSocketClient) -> None:
        # The contract counts the request itself as the press.
        done = await client.act("phone.unpair", {"request_id": "req-unpair"})
        assert isinstance(done, dict), done

    async def scene(made: Served, counted: _CountedTransport) -> Phone:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        client = await _hello(made)
        assert (await _phone(client)).paired
        await unpaired(client)
        await until(lambda: counted.closed == 1, "close the phone's channel")
        after = await _phone(client)
        await client.close()
        stop_politely()
        assert await ended(running) == 0
        return after

    made = served(short_tmp)
    wiring = LinkWiring(made.folder / "settings.toml", (wire_phone,))
    made.parts = dataclasses.replace(made.parts, wiring=wiring)
    counted = _CountedTransport(made.api)
    made.api.transport = counted
    after = asyncio.run(scene(made, counted))
    assert not after.paired and after.since is None
    assert read_owner(made.folder) == Owner(zone=ZONE)

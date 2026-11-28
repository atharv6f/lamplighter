"""The promises of the channel port, checked on every channel.

The promises about a message given again after a restart are checked on
the scripted channel only, because a terminal cannot give a typed line
again.
"""

import asyncio
from collections.abc import Callable, Iterator, Sequence
from contextlib import aclosing

import pytest

from lamplighter.adapters import ScriptedChannel
from lamplighter.adapters.in_memory import InMemoryInbox
from lamplighter.ports import (
    Accepted,
    Capabilities,
    DeliveryReceipt,
    Failure,
    Inbound,
    Outbound,
)
from tests.contract.channels import KINDS, Played
from tests.fake_clock import FakeClock
from tests.run_history import inbound

type Kind = Callable[[Sequence[str]], Played]


@pytest.fixture(params=sorted(KINDS))
def kind(request: pytest.FixtureRequest) -> Iterator[Kind]:
    made: list[Played] = []

    def make(lines: Sequence[str]) -> Played:
        played = KINDS[request.param](lines)
        made.append(played)
        return played

    yield make
    for played in made:
        played.finish()


def note(text: str, seq: int = 3) -> Outbound:
    return Outbound(out_id=f"out-{seq}", session_id="sess-a", kind="reply", text=text)


async def everything(played: Played) -> list[Inbound]:
    # Each message is acked, as the intake does, since a channel that keeps
    # a place gives a message again until it is.
    got: list[Inbound] = []
    if played.count == 0:
        return got
    async with aclosing(played.channel.receive()) as arriving:
        async for message in arriving:
            got.append(message)
            await played.channel.ack(message.native_id)
            if len(got) == played.count:
                break
    return got


def test_each_line_arrives_in_order_from_a_known_sender(kind: Kind) -> None:
    async def scenario() -> None:
        played = kind(["Hello there.", "Note one."])
        got = await everything(played)
        assert [message.text for message in got] == ["Hello there.", "Note one."]
        assert [message.kind for message in got] == ["message", "message"]
        assert all(message.sender.verified for message in got)
        assert len({message.native_id for message in got}) == 2

    asyncio.run(scenario())


def test_what_arrives_is_accepted_by_the_inbox_and_can_be_acked(kind: Kind) -> None:
    async def scenario() -> None:
        played = kind(["Hello there."])
        inbox = InMemoryInbox(10_000)
        for message in await everything(played):
            accepted = await inbox.accept(message)
            assert isinstance(accepted, Accepted) and accepted.is_new
            assert await played.channel.ack(message.native_id) is None

    asyncio.run(scenario())


def test_a_send_shows_the_text_and_gives_a_receipt(kind: Kind) -> None:
    async def scenario() -> None:
        played = kind([])
        await everything(played)
        receipt = await played.channel.send(note("The kettle is on."))
        assert isinstance(receipt, DeliveryReceipt)
        assert "The kettle is on." in played.shown()

    asyncio.run(scenario())


def test_a_second_send_shows_it_a_second_time(kind: Kind) -> None:
    async def scenario() -> None:
        played = kind([])
        await everything(played)
        await played.channel.send(note("The kettle is on."))
        await played.channel.send(note("The kettle is on."))
        assert played.shown().count("The kettle is on.") == 2

    asyncio.run(scenario())


def test_what_a_channel_can_do_stays_the_same_as_it_works(kind: Kind) -> None:
    async def scenario() -> None:
        played = kind(["Hello there."])
        before = played.channel.capabilities
        await everything(played)
        await played.channel.send(note("The kettle is on."))
        assert played.channel.capabilities == before

    asyncio.run(scenario())


def test_progress_returns_soon(kind: Kind) -> None:
    async def scenario() -> None:
        played = kind([])
        async with asyncio.timeout(10):
            await played.channel.show_progress("run-1", "Reading the made-up notes.")
            await played.channel.show_progress("run-1", "Writing the reply.")

    asyncio.run(scenario())


@pytest.mark.parametrize("name", ["scripted", "terminal"])
def test_a_channel_that_cannot_edit_shows_no_progress(name: str) -> None:
    # It could never replace the line, so each step would stay on screen.
    async def scenario() -> None:
        played = KINDS[name]([])
        try:
            assert not played.channel.capabilities.edits
            await played.channel.show_progress("run-1", "Reading the made-up notes.")
            assert "Reading the made-up notes." not in played.shown()
        finally:
            played.finish()

    asyncio.run(scenario())


def test_a_terminal_has_no_buttons_no_edits_and_stays_on_the_mac() -> None:
    played = KINDS["terminal"]([])
    try:
        assert played.channel.capabilities == Capabilities(
            buttons=False, edits=False, leaves_mac=False
        )
    finally:
        played.finish()


def test_a_message_given_again_is_the_same_message_to_the_inbox() -> None:
    async def scenario() -> None:
        first = inbound("n1", "Note one.")
        messages = [first, inbound("n2")]
        channel = ScriptedChannel(messages, FakeClock(), repeat_first=True)
        inbox = InMemoryInbox(10_000)
        news: list[bool] = []
        async for message in channel.receive():
            accepted = await inbox.accept(message)
            assert isinstance(accepted, Accepted)
            news.append(accepted.is_new)
        assert news == [True, True, False]

    asyncio.run(scenario())


def test_conversations_given_out_of_order_each_keep_their_own_order() -> None:
    async def scenario() -> None:
        messages = [
            inbound("a1", session="sess-a"),
            inbound("b1", session="sess-b"),
            inbound("a2", session="sess-a"),
        ]
        channel = ScriptedChannel(messages, FakeClock(), out_of_order=True)
        got = [m.native_id for m in await everything(Played(channel, str, 3))]
        assert got == ["b1", "a1", "a2"]

    asyncio.run(scenario())


def test_a_send_that_may_have_gone_out_says_so() -> None:
    async def scenario() -> None:
        channel = ScriptedChannel([], FakeClock(), fail_first_send=True)
        failed = await channel.send(note("The kettle is on."))
        assert isinstance(failed, Failure) and failed.effect == "unknown"
        assert isinstance(await channel.send(note("Again.")), DeliveryReceipt)

    asyncio.run(scenario())

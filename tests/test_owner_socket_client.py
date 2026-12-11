"""The owner link's socket client, against the socket's server and a held link."""

import asyncio
from pathlib import Path

from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.ports.owner_link import Refusal, Watch, connection_ended
from lamplighter.ports.owner_records import LinkHelloReturns, WatchSignalParams
from tests.owner_link.greeted import HELLO
from tests.owner_link.samples import sample_record
from tests.test_owner_socket import SNAPSHOT, Server, scene, until

SIGNAL = sample_record(WatchSignalParams)


async def watching(client: OwnerSocketClient) -> Watch:
    assert isinstance(await client.hello(HELLO), LinkHelloReturns)
    watch = await client.watch(None)
    assert isinstance(watch, Watch), watch
    return watch


def test_a_watch_gives_its_snapshot_and_then_its_messages(short_tmp: Path) -> None:
    server = Server(short_tmp)

    async def play() -> None:
        client = OwnerSocketClient(server.path)
        watch = await watching(client)
        assert watch.snapshot == SNAPSHOT
        server.calls.streams[0].messages.put_nowait(SIGNAL)
        assert await watch.stream.next() == SIGNAL
        await client.close()

    scene(server, play())


def test_a_second_watch_is_refused_and_the_first_keeps_its_messages(
    short_tmp: Path,
) -> None:
    server = Server(short_tmp)

    async def play() -> None:
        client = OwnerSocketClient(server.path)
        watch = await watching(client)
        second = await client.watch(None)
        assert isinstance(second, Refusal) and second.reason == "already_watching"
        server.calls.streams[0].messages.put_nowait(SIGNAL)
        assert await watch.stream.next() == SIGNAL
        await client.close()

    scene(server, play())


def test_a_stream_the_service_ends_ends_on_the_client_and_so_does_the_connection(
    short_tmp: Path,
) -> None:
    server = Server(short_tmp)

    async def play() -> None:
        client = OwnerSocketClient(server.path)
        watch = await watching(client)
        server.calls.streams[0].messages.put_nowait(None)
        assert await asyncio.wait_for(watch.stream.next(), 10) is None
        assert await client.read("status.get", {"tag": "r1"}) == connection_ended()

    scene(server, play())


def test_watch_close_ends_the_stream_on_both_sides(short_tmp: Path) -> None:
    server = Server(short_tmp)

    async def play() -> None:
        client = OwnerSocketClient(server.path)
        watch = await watching(client)
        await watch.stream.close()
        assert await watch.stream.next() is None
        await until(lambda: server.calls.streams[0].closed, "close on the service")
        assert isinstance(await client.watch(None), Watch)
        await client.close()

    scene(server, play())


def test_calls_made_at_once_on_a_new_client_share_one_connection(
    short_tmp: Path,
) -> None:
    server = Server(short_tmp)

    async def play() -> None:
        client = OwnerSocketClient(server.path)
        hello, status = await asyncio.gather(
            client.hello(HELLO), client.read("status.get", {"tag": "r1"})
        )
        assert isinstance(hello, LinkHelloReturns)
        assert status == {"tag": "r1", "pad": ""}
        assert server.links_made == 1
        await client.close()

    scene(server, play())


def test_after_close_the_stream_ends_and_every_call_is_refused(
    short_tmp: Path,
) -> None:
    server = Server(short_tmp)

    async def play() -> None:
        client = OwnerSocketClient(server.path)
        watch = await watching(client)
        await client.close()
        assert await asyncio.wait_for(watch.stream.next(), 10) is None
        assert await client.read("status.get", {"tag": "r1"}) == connection_ended()
        assert await client.hello(HELLO) == connection_ended()
        assert server.links_made == 1

    scene(server, play())


def test_a_service_that_is_not_there_gives_connection_ended(short_tmp: Path) -> None:
    client = OwnerSocketClient(short_tmp / "service.sock")
    assert asyncio.run(client.hello(HELLO)) == connection_ended()

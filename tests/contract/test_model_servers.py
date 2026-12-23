"""The promises of the model servers port, checked on every adapter of it."""

import asyncio
from collections.abc import Callable

import pytest

from lamplighter.adapters import FakeModelServers
from lamplighter.ports import ModelServers
from tests.made_up_servers import MadeUpMac


def _full() -> ModelServers:
    return MadeUpMac().servers()


def _full_fake() -> ModelServers:
    return FakeModelServers(asyncio.run(MadeUpMac().servers().look()))


KINDS: dict[str, tuple[Callable[[], ModelServers], Callable[[], ModelServers]]] = {
    "this mac": (_full, lambda: MadeUpMac(programs={}).servers()),
    "fake": (_full_fake, lambda: FakeModelServers([])),
}


@pytest.fixture(params=KINDS.values(), ids=list(KINDS))
def kind(
    request: pytest.FixtureRequest,
) -> tuple[Callable[[], ModelServers], Callable[[], ModelServers]]:
    return request.param


type Kind = tuple[Callable[[], ModelServers], Callable[[], ModelServers]]


def test_each_server_there_is_given_in_the_same_order(kind: Kind) -> None:
    servers = kind[0]()

    async def twice() -> None:
        first = await servers.look()
        assert [server.kind for server in first] == ["ollama", "lm_studio", "llama_cpp"]
        assert await servers.look() == first

    asyncio.run(twice())


def test_no_server_is_an_empty_answer(kind: Kind) -> None:
    assert asyncio.run(kind[1]().look()) == ()


def test_only_a_ready_server_has_models(kind: Kind) -> None:
    for server in asyncio.run(kind[0]().look()):
        assert (server.state == "ready") == bool(server.models)

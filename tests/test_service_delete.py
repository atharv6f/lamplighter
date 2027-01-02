"""Tests of deleting a chat through the running service, while another one works."""

import asyncio
from pathlib import Path

from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.app.chat import Stores
from lamplighter.app.service import run_service
from lamplighter.ports import Event, Failure, JsonObject, owner_wire
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    ClientInfo,
    LinkHelloParams,
    SessionListReturns,
)
from tests.pending_undo_kit import seeded, with_stores
from tests.run_history import History
from tests.service_kit import (
    REAL_BOUND_S,
    ended,
    sent_starting,
    served,
    stop_politely,
    until,
    wired_as_main,
)

IDLE = "sess-a"
HELLO = LinkHelloParams(protocols=(1,), client=ClientInfo(name="app", version="1"))


async def _save_idle_chat(stores: Stores) -> None:
    """Save a chat whose one run is over."""
    history = History(IDLE)
    history.start().answered()
    await seeded(stores, IDLE, history)


async def _newest_shown(client: OwnerSocketClient) -> int | None:
    """Give the idle chat's newest place, as the app's list of chats shows it."""
    found = await client.read("session.list", {})
    assert not isinstance(found, Refusal), found
    listed = owner_wire.read_result(SessionListReturns, found)
    assert isinstance(listed, SessionListReturns), listed
    [chat] = [session for session in listed.sessions if session.id == IDLE]
    return chat.newest_pos


def test_a_chat_is_deleted_while_another_one_works(short_tmp: Path) -> None:
    made = wired_as_main(served(short_tmp, held=True))
    with_stores(made.config, _save_idle_chat)

    async def scene() -> tuple[object, bool, int]:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        socket = made.folder / SOCKET_FILE
        await until(socket.exists, "open its socket")
        client = OwnerSocketClient(socket)
        assert not isinstance(await client.hello(HELLO), Refusal)
        # The other chat's turn goes on until its model is released below.
        made.api.message("Hello.")
        await until(lambda: made.model.begun == 1, "ask the model")
        newest = await _newest_shown(client)
        params: JsonObject = {"session": IDLE, "expect": newest, "request_id": "r1"}
        # The service's clock stands still, so a delete that waited for the other
        # chat would wait for good.
        deleting = client.act("session.delete", params)
        answer = await asyncio.wait_for(deleting, REAL_BOUND_S)
        answered = bool(sent_starting(made.api, "Answer 1."))
        made.model.release()
        await until(lambda: bool(sent_starting(made.api, "Answer 1.")), "answer")
        await client.close()
        stop_politely()
        return answer, answered, await ended(running)

    answer, answered_before, code = asyncio.run(scene())

    assert not isinstance(answer, Refusal), answer
    assert (answered_before, code) == (False, 0)
    left: list[tuple[Event, ...]] = []

    async def read(stores: Stores) -> None:
        events = await stores.log.read(IDLE, 0)
        assert not isinstance(events, Failure), events
        left.append(events)

    with_stores(made.config, read)
    assert left == [()]

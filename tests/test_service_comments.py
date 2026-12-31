"""The service answers comments on artifacts beside its chats."""

import asyncio
from pathlib import Path

from lamplighter.adapters.markdown_documents import MarkdownDocuments
from lamplighter.adapters.owner_socket_client import OwnerSocketClient
from lamplighter.adapters.owner_socket_server import SOCKET_FILE
from lamplighter.app.safe_mode import count_start
from lamplighter.app.service import run_service
from lamplighter.ports import ArtifactComment, Failure, NewComment
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import LinkHelloReturns
from tests.artifact_forms import ids_from
from tests.artifact_kit import ARTIFACT, YOU, World, open_world
from tests.comment_kit import Does, helper_model
from tests.owner_link.greeted import HELLO
from tests.service_kit import (
    PID,
    Served,
    ended,
    served,
    stop_politely,
    until,
    wired_as_main,
)
from tests.sqlite.helpers import run

COMMENT = "c-000000000001"
DOES = {"Shorter": Does("It's shorter now.", lambda message: "Bring rolls.")}


def commented(world: World) -> None:
    """Make a document, and save a comment on its first paragraph."""
    parts = MarkdownDocuments().read("Bring bread.\n\nBring cheese.", ids_from(0))
    assert isinstance(parts, tuple), parts
    world.make(*parts)
    saved = run(
        world.comments.add(
            NewComment(
                comment_id=COMMENT,
                artifact_id=ARTIFACT,
                part_id=parts[0].part_id,
                at_version=1,
                marked=None,
                session_id=None,
                written_in_chat=True,
                text="Shorter",
                by=YOU,
                asker="you",
                outside=False,
            )
        )
    )
    assert saved is None, saved


async def newest_state(world: World) -> str:
    found = await world.comments.get(COMMENT)
    assert isinstance(found, ArtifactComment), found
    return found.lines[-1].state


def world_of(made: Served) -> World:
    """Open the service's own database a second time, as another reader."""
    return open_world(made.folder)


def test_a_comment_saved_before_the_start_is_answered(short_tmp: Path) -> None:
    made = served(short_tmp, helper_model(DOES))
    world = world_of(made)
    commented(world)

    async def scenario() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        states = ["waiting"]

        def answered() -> bool:
            return states[-1] == "done"

        for _ in range(2_000):
            states.append(await newest_state(world))
            if answered():
                break
            await asyncio.sleep(0.002)
        await until(answered, "answer the comment")
        stop_politely()
        return await ended(running)

    assert asyncio.run(scenario()) == 0
    form = MarkdownDocuments()
    at = world.now()
    assert form.written(at, form.scope(at, None)) == "Bring rolls.\n\nBring cheese."
    # Nobody is sent it: the answer is under the comment.
    assert made.api.sent_texts() == []
    world.connection.close()


def test_a_comment_written_in_the_app_is_worked_on_at_once(short_tmp: Path) -> None:
    made = wired_as_main(served(short_tmp, helper_model(DOES)))
    world = world_of(made)
    parts = MarkdownDocuments().read("Bring bread.", ids_from(0))
    assert isinstance(parts, tuple), parts
    world.make(*parts)
    comment = {
        "request_id": "made-up-1",
        "comment": COMMENT,
        "artifact": ARTIFACT,
        "part": parts[0].part_id,
        "version": 1,
        "written_in_chat": False,
        "text": "Shorter",
    }

    async def scenario() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        socket = made.folder / SOCKET_FILE
        await until(socket.exists, "open its socket")
        client = OwnerSocketClient(socket)
        hello = await client.hello(HELLO)
        assert isinstance(hello, LinkHelloReturns), hello
        said = await client.act("artifact.comment", comment)
        assert not isinstance(said, Refusal), said
        began = made.clock.now()
        # The clock stands still, so only the act's own word starts it.
        for _ in range(2_000):
            if await newest_state(world) == "done":
                break
            await asyncio.sleep(0.002)
        assert await newest_state(world) == "done"
        assert made.clock.now() == began
        stop_politely()
        return await ended(running)

    assert asyncio.run(scenario()) == 0
    world.connection.close()


def test_safe_mode_leaves_a_comment_as_it_is(short_tmp: Path) -> None:
    made = served(short_tmp, helper_model(DOES))
    world = world_of(made)
    commented(world)
    for pid in range(PID + 1, PID + 4):
        assert not isinstance(count_start(made.folder, made.clock.now(), pid), Failure)

    async def scenario() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        await until(lambda: bool(made.api.sent_texts()), "say it is in safe mode")
        await made.clock.advance(60.0)
        stop_politely()
        return await ended(running)

    asyncio.run(scenario())
    assert asyncio.run(newest_state(world)) == "waiting"
    assert made.model.requests == []
    world.connection.close()


def test_a_delete_stops_the_helper_and_what_comes_back_is_answered(
    short_tmp: Path,
) -> None:
    made = wired_as_main(served(short_tmp, helper_model(DOES), held=True))
    world = world_of(made)
    commented(world)

    async def scenario() -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        socket = made.folder / SOCKET_FILE
        await until(socket.exists, "open its socket")
        client = OwnerSocketClient(socket)
        assert isinstance(await client.hello(HELLO), LinkHelloReturns)
        await until(lambda: made.model.begun == 1, "ask the model")
        gone = await client.act(
            "artifact.comment_delete", {"request_id": "made-up-1", "comment": COMMENT}
        )
        assert not isinstance(gone, Refusal), gone
        made.model.release()
        # Long enough for a helper that was not stopped to end its run.
        await asyncio.sleep(0.2)
        assert made.model.requests == []
        assert await world.comments.get(COMMENT) is None
        back = await client.act(
            "deleted.bring_back",
            {"request_id": "made-up-2", "thing_kind": "comment", "id": COMMENT},
        )
        assert not isinstance(back, Refusal), back
        for _ in range(2_000):
            if await newest_state(world) == "done":
                break
            await asyncio.sleep(0.002)
        assert await newest_state(world) == "done"
        stop_politely()
        return await ended(running)

    assert asyncio.run(scenario()) == 0
    world.connection.close()

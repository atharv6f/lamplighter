"""The promises of the names of places, checked on every adapter of it.

A made-up service posts to a board by its id, and tells what a board is called.
Of the two tools here, only `post` goes to one.
"""

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

import httpx
import pytest

from lamplighter.adapters import FakePlaceNames
from lamplighter.app.connector_approval import approved
from lamplighter.app.connector_file import MappingFile, read_mapping
from lamplighter.ports import ConnectorServer, JsonObject, PlaceNamed, PlaceNames
from tests.test_connector_approval import BOARD_NAME, NAMED_FILE
from tests.test_connector_file import limits
from tests.test_mcp_provider import Built, NotesServer, broken, build, text

BOARD = "B0123"
POST: JsonObject = {"title": BOARD, "text": "Made-up #general, honest."}

type Answer = Callable[[dict[str, Any]], httpx.Response]


class World(Protocol):
    names: PlaceNames
    post: str
    other: str

    def cannot_say(self) -> None: ...


class FakeWorld:
    post, other = "notes__add_note", "notes__list_notes"

    def __init__(self) -> None:
        self.known = {BOARD: "#launch"}
        self.names: PlaceNames = FakePlaceNames({self.post: "title"}, self.known)

    def cannot_say(self) -> None:
        self.known.clear()


class McpWorld:
    post, other = "notes__add_note", "notes__list_notes"

    def __init__(self, tokens: list[str] | None = None) -> None:
        server = NotesServer()
        server.tools.append(BOARD_NAME)
        server.answers["board_name"] = [
            lambda body: text(
                body["id"], "#launch", structuredContent={"name": "#launch"}
            )
        ]
        self.built: Built = build(server, tokens, record(server))
        self.names: PlaceNames = self.built.place_names

    def cannot_say(self) -> None:
        self.answers(lambda body: text(body["id"], "Made up: no.", isError=True))

    def answers(self, answer: Answer) -> None:
        self.built.server.answers["board_name"] = [answer]


def record(server: NotesServer) -> ConnectorServer:
    found = read_mapping("notes", NAMED_FILE.encode(), limits(Path()))
    assert isinstance(found, MappingFile), found
    ready = approved(found, {tool["name"]: tool for tool in server.tools})
    assert isinstance(ready, ConnectorServer), ready
    return ready


WORLDS: dict[str, Callable[[], World]] = {"fake": FakeWorld, "mcp": McpWorld}


@pytest.fixture(params=sorted(WORLDS))
def world(request: pytest.FixtureRequest) -> World:
    return WORLDS[request.param]()


def named(world: World, tool: str, arguments: JsonObject) -> PlaceNamed | None:
    async def scenario() -> PlaceNamed | None:
        try:
            return await world.names.name_of(tool, arguments)
        finally:
            if isinstance(world, McpWorld):
                await world.built.link.close()

    return asyncio.run(asyncio.wait_for(scenario(), 30))


def test_a_place_is_named_as_its_service_names_it(world: World) -> None:
    assert named(world, world.post, POST) == PlaceNamed(BOARD, "#launch")


def test_a_name_that_cannot_be_read_leaves_the_id_alone(world: World) -> None:
    world.cannot_say()
    assert named(world, world.post, POST) == PlaceNamed(BOARD, None)


@pytest.mark.parametrize("arguments", [{}, {"title": ""}, {"title": 7}])
def test_a_call_that_says_no_place_has_none(
    world: World, arguments: JsonObject
) -> None:
    assert named(world, world.post, arguments) is None


def test_a_tool_that_goes_to_no_such_place_has_none(world: World) -> None:
    assert named(world, world.other, POST) is None


def test_only_the_id_is_sent_and_never_what_the_message_says() -> None:
    world = McpWorld()
    named(world, world.post, POST)
    assert world.built.server.calls == [("board_name", {"title": BOARD})]


def test_a_token_that_ran_out_is_renewed_before_the_name_is_given_up() -> None:
    world = McpWorld(["made-up-token-1", "made-up-token-2"])
    world.built.server.token = "made-up-token-2"
    assert named(world, world.post, POST) == PlaceNamed(BOARD, "#launch")


def saying(**result: Any) -> Answer:
    return lambda body: text(body["id"], "#launch", **result)


@pytest.mark.parametrize(
    "answer",
    [
        broken,
        saying(),
        saying(structuredContent={"name": ""}),
        saying(structuredContent={"name": 7}),
        saying(structuredContent={"name": "#launch"}, isError=True),
    ],
    ids=["broken", "only text", "empty", "a number", "an error"],
)
def test_an_answer_with_no_name_in_it_is_no_name(answer: Answer) -> None:
    world = McpWorld()
    world.answers(answer)
    assert named(world, world.post, POST) == PlaceNamed(BOARD, None)


def test_the_question_waits_only_so_long_for_a_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The server's own time, which its file sets, is minutes.
    monkeypatch.setattr("lamplighter.adapters.mcp.place_names._MOST_SECONDS", 0.0)
    world = McpWorld()
    assert named(world, world.post, POST) == PlaceNamed(BOARD, None)

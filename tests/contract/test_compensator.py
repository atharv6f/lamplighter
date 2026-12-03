"""The promises of the compensator, checked on every adapter of it.

The server `notes` has `delete_note` approved, and `create_note`, which
no recipe here names. Nothing else is approved.
"""

import asyncio
from collections.abc import Callable
from typing import Any, Protocol

import pytest

from lamplighter.adapters import FakeCompensator
from lamplighter.ports import Compensated, Compensator, Failure, JsonObject
from tests.test_mcp_provider import Built, build, text

DELETE: JsonObject = {
    "kind": "compensate",
    "v": 1,
    "server": "notes",
    "tool": "delete_note",
    "arguments": {"id": "n-7"},
    "note": "Made-up.",
}


class World(Protocol):
    """One compensator, what reached its server, and a way to make it say no."""

    compensator: Compensator

    def sent(self) -> list[tuple[str, dict[str, Any]]]: ...

    def says_it_failed(self, words: str) -> None: ...


class FakeWorld:
    def __init__(self) -> None:
        self.fake = FakeCompensator({"notes": ["create_note", "delete_note"]})
        self.compensator: Compensator = self.fake

    def sent(self) -> list[tuple[str, dict[str, Any]]]:
        sent: list[tuple[str, dict[str, Any]]] = []
        for call in self.fake.calls:
            arguments = call["arguments"]
            assert isinstance(arguments, dict)
            sent.append((str(call["tool"]), dict(arguments)))
        return sent

    def says_it_failed(self, words: str) -> None:
        self.fake.answer = Compensated(is_error=True, text=words)


class McpWorld:
    def __init__(self) -> None:
        self.built: Built = build()
        self.compensator: Compensator = self.built.compensator

    def sent(self) -> list[tuple[str, dict[str, Any]]]:
        return list(self.built.server.calls)

    def says_it_failed(self, words: str) -> None:
        self.built.server.answers["delete_note"] = [
            lambda body: text(body["id"], words, isError=True)
        ]


WORLDS: dict[str, Callable[[], World]] = {"fake": FakeWorld, "mcp": McpWorld}


@pytest.fixture(params=sorted(WORLDS))
def world(request: pytest.FixtureRequest) -> World:
    return WORLDS[request.param]()


def compensated(world: World, recipe: JsonObject) -> Compensated | Failure:
    async def scenario() -> Compensated | Failure:
        try:
            return await world.compensator.compensate(recipe)
        finally:
            if isinstance(world, McpWorld):
                await world.built.link.close()

    return asyncio.run(asyncio.wait_for(scenario(), 30))


def test_an_approved_recipe_is_sent_once_with_its_arguments(world: World) -> None:
    got = compensated(world, DELETE)
    assert isinstance(got, Compensated), got
    assert got.is_error is False
    assert world.sent() == [("delete_note", {"id": "n-7"})]


def test_an_answer_that_says_it_failed_is_given_as_an_error(world: World) -> None:
    world.says_it_failed("Made up: no such note.")
    got = compensated(world, DELETE)
    assert got == Compensated(is_error=True, text="Made up: no such note.")
    assert len(world.sent()) == 1


@pytest.mark.parametrize(
    ("server", "tool"),
    [("calendar", "delete_event"), ("notes", "share_note")],
)
def test_a_tool_not_approved_now_is_denied_with_nothing_sent(
    world: World, server: str, tool: str
) -> None:
    got = compensated(world, {**DELETE, "server": server, "tool": tool})
    assert isinstance(got, Failure), got
    assert (got.kind, got.effect) == ("denied", "none")
    assert "no longer approved" in got.message
    assert world.sent() == []


@pytest.mark.parametrize(
    "recipe",
    [
        {**DELETE, "kind": "result_lacks_undo"},
        {**DELETE, "server": 7},
        {**DELETE, "tool": ["delete_note"]},
        {**DELETE, "arguments": "n-7"},
        {"kind": "compensate", "v": 1},
    ],
    ids=["another kind", "server", "tool", "arguments", "empty"],
)
def test_a_recipe_of_another_shape_is_a_bug_and_sends_nothing(
    world: World, recipe: JsonObject
) -> None:
    with pytest.raises(ValueError, match="not a compensate recipe"):
        compensated(world, recipe)
    assert world.sent() == []


def test_the_fake_logs_no_call_its_answer_says_was_not_sent() -> None:
    fake = FakeCompensator({"notes": ["delete_note"]})
    fake.answer = Failure("unavailable", "none", "Made up: not reached.", "test")
    assert asyncio.run(fake.compensate(DELETE)) == fake.answer
    assert fake.calls == []

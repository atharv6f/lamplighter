"""Every tool provider that wraps another passes your yes to a server's question on.

And it passes the server's question back as it is.
"""

import asyncio
import dataclasses
from collections.abc import Callable

import pytest

from lamplighter.app.joined_tools import JoinedTools
from lamplighter.app.only_tools import OnlyTools
from lamplighter.app.visible_results import VisibleResults
from lamplighter.core.load_tools import WithLoadTools
from lamplighter.ports import (
    Failure,
    JsonObject,
    Plan,
    ToolEntry,
    ToolProvider,
    ToolResult,
    ToolSpec,
)
from tests.asking_tools import QUESTION, AskingTools
from tests.port_counter import CountedTools, Counter
from tests.run_history import SPEC

ASKED = "made-up-question-hash"
PLAN = Plan(target="made-up", probe=None, undo=None)
SCHEMA: JsonObject = {"type": "object", "properties": {}}


class Recording:
    """Two made-up tools that note the `confirmed` each call was given."""

    def __init__(self) -> None:
        self.given: list[str | None] = []

    def list_tools(self) -> tuple[ToolEntry, ...]:
        look = ToolSpec("look", "A made-up read.", SCHEMA)
        put = ToolSpec("put", "A made-up change.", SCHEMA)
        return (
            ToolEntry(look, "read", 100, False, False, False, False),
            ToolEntry(put, "reversible_write", 100, False, False, False, False),
        )

    def target(self, name: str, arguments: JsonObject) -> str:
        del arguments
        return name

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        del name, arguments
        self.given.append(confirmed)
        return ToolResult("Looked.", False, "none")

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        del name, arguments
        return PLAN

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        del name, arguments, plan
        self.given.append(confirmed)
        return ToolResult("Put.", False, "done")

    async def check(self, probe: JsonObject) -> bool | None:
        del probe
        return None


class Empty:
    """A provider with no tools, to join with."""

    def list_tools(self) -> tuple[ToolEntry, ...]:
        return ()

    def target(self, name: str, arguments: JsonObject) -> str:
        raise AssertionError(name)

    async def call(
        self, name: str, arguments: JsonObject, confirmed: str | None = None
    ) -> ToolResult | Failure:
        raise AssertionError(name)

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        raise AssertionError(name)

    async def apply(
        self, name: str, arguments: JsonObject, plan: Plan, confirmed: str | None = None
    ) -> ToolResult | Failure:
        raise AssertionError(name)

    async def check(self, probe: JsonObject) -> bool | None:
        return None


WRAPPERS: dict[str, Callable[[ToolProvider], ToolProvider]] = {
    "joined": lambda inner: JoinedTools(Empty(), inner),
    "only": lambda inner: OnlyTools(inner, ["look", "put"]),
    "visible": VisibleResults,
    "with_load_tools": lambda inner: WithLoadTools(inner, SPEC, (), ()),
    # The kill tests wrap the real tools in it, so a confirmed call that
    # lost its yes there would test nothing.
    "counted": lambda inner: CountedTools(inner, Counter()),
}


@pytest.mark.parametrize("wrap", WRAPPERS.values(), ids=list(WRAPPERS))
def test_a_wrapper_passes_confirmed_on_to_a_read_and_a_change(
    wrap: Callable[[ToolProvider], ToolProvider],
) -> None:
    inner = Recording()
    tools = wrap(inner)

    async def scene() -> None:
        await tools.call("look", {}, ASKED)
        await tools.apply("put", {}, PLAN, ASKED)
        await tools.call("look", {})

    asyncio.run(scene())
    assert inner.given == [ASKED, ASKED, None]


@pytest.mark.parametrize("wrap", WRAPPERS.values(), ids=list(WRAPPERS))
def test_a_wrapper_gives_a_server_s_question_back_as_it_is(
    wrap: Callable[[ToolProvider], ToolProvider],
) -> None:
    # A hidden character shows a wrapper that would rewrite the words.
    hidden = dataclasses.replace(QUESTION, text="Made-up\u200b mail asks.")
    tools = wrap(AskingTools(question=hidden))

    async def scene() -> list[object]:
        looked = await tools.call("look", {})
        put = await tools.apply("put", {}, PLAN)
        return [looked, put]

    assert asyncio.run(scene()) == [hidden, hidden]

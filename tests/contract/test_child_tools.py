"""The promises of the child tools port: `open` is safe to repeat, `close` once."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field

import pytest

from lamplighter.adapters import ScriptedTools
from lamplighter.app.child_tools import ChildToolsMap, OpenedChild
from lamplighter.core.no_child_tools import NoChildTools
from lamplighter.ports import ChildStart, ChildTools, Failure

START = ChildStart(
    child_session_id="c" + "1" * 24, kind="read_pages", depth=1, settings={}
)
OTHER = ChildStart(
    child_session_id="c" + "2" * 24, kind="read_pages", depth=1, settings={}
)


@dataclass
class Builder:
    """Builds made-up tools for each child and counts each build and close."""

    built: list[str] = field(default_factory=list[str])
    closed: list[str] = field(default_factory=list[str])
    down: bool = False

    async def open_child(self, start: ChildStart) -> OpenedChild | Failure:
        if self.down:
            return Failure("unavailable", "none", "The made-up engine is off.", "t")
        self.built.append(start.child_session_id)

        async def close() -> None:
            self.closed.append(start.child_session_id)

        return OpenedChild(ScriptedTools([]), close)


KINDS: dict[str, Callable[[], ChildTools]] = {
    "map": lambda: ChildToolsMap(Builder().open_child),
    "none": NoChildTools,
}


@pytest.fixture(params=list(KINDS.values()), ids=list(KINDS))
def child_tools(request: pytest.FixtureRequest) -> ChildTools:
    make: Callable[[], ChildTools] = request.param
    return make()


def test_a_second_open_gives_the_same_answer(child_tools: ChildTools) -> None:
    async def both() -> None:
        first = await child_tools.open(START)
        second = await child_tools.open(START)
        if isinstance(first, Failure):
            assert isinstance(second, Failure) and second.kind == first.kind
        else:
            assert second is first

    asyncio.run(both())


def test_a_close_of_a_child_never_opened_does_nothing(child_tools: ChildTools) -> None:
    asyncio.run(child_tools.close(START.child_session_id))


def test_a_close_lets_go_once_and_a_later_open_builds_again() -> None:
    async def run() -> None:
        builder = Builder()
        tools = ChildToolsMap(builder.open_child)
        assert not isinstance(await tools.open(START), Failure)
        await tools.close(START.child_session_id)
        await tools.close(START.child_session_id)
        assert builder.closed == [START.child_session_id]
        assert not isinstance(await tools.open(START), Failure)
        assert builder.built == [START.child_session_id] * 2

    asyncio.run(run())


def test_each_child_has_its_own_tools() -> None:
    async def run() -> None:
        tools = ChildToolsMap(Builder().open_child)
        first, other = await tools.open(START), await tools.open(OTHER)
        assert not isinstance(first, Failure) and not isinstance(other, Failure)
        assert first is not other

    asyncio.run(run())


def test_a_build_that_failed_is_tried_again_on_the_next_open() -> None:
    async def run() -> None:
        builder = Builder(down=True)
        tools = ChildToolsMap(builder.open_child)
        failed = await tools.open(START)
        assert isinstance(failed, Failure) and failed.kind == "unavailable"
        builder.down = False
        assert not isinstance(await tools.open(START), Failure)
        assert builder.built == [START.child_session_id]

    asyncio.run(run())


def test_close_all_lets_every_open_child_go() -> None:
    async def run() -> None:
        builder = Builder()
        tools = ChildToolsMap(builder.open_child)
        await tools.open(OTHER)
        await tools.open(START)
        await tools.close_all()
        assert sorted(builder.closed) == sorted(
            [START.child_session_id, OTHER.child_session_id]
        )
        await tools.close_all()
        assert len(builder.closed) == 2

    asyncio.run(run())

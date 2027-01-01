"""A page waits for the app to lay it out, and the wait always ends."""

import asyncio
from dataclasses import dataclass, field

from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.core.page_layouts import PageLayouts, WantedLayout
from lamplighter.ports import Failure

ARTIFACT = "a-00000000000a"
LONG = 60.0


@dataclass
class Told:
    """What the list held each time the app was told that it changed."""

    waits: PageLayouts
    lists: list[tuple[str, ...]] = field(default_factory=list[tuple[str, ...]])

    def note(self) -> None:
        """Note the list as it is."""
        self.lists.append(tuple(each.layout_id for each in self.waits.wanted()))


def opened(wait_s: float = LONG) -> tuple[PageLayouts, Told]:
    """Give the waits with an app that listens."""
    waits = PageLayouts(CountingIds("w"), wait_s)
    told = Told(waits)
    waits.connect(watched=lambda: True, changed=told.note)
    return waits, told


def test_each_wait_gets_its_own_answer_and_the_first_one_counts() -> None:
    async def both() -> None:
        waits, told = opened()
        first = asyncio.create_task(waits.measured(ARTIFACT, 1, None))
        second = asyncio.create_task(waits.measured(ARTIFACT, 2, None))
        await asyncio.sleep(0)
        assert waits.wanted() == (
            WantedLayout("w-0001", ARTIFACT, 1, None),
            WantedLayout("w-0002", ARTIFACT, 2, None),
        )
        waits.answer("w-0002", "two")
        waits.answer("w-0002", "two again")
        waits.answer("w-0001", "one")
        waits.answer("w-9999", "nobody asked")
        assert await asyncio.gather(first, second) == ["one", "two"]
        assert waits.wanted() == ()
        assert told.lists[:2] == [("w-0001",), ("w-0001", "w-0002")]
        assert told.lists[-1] == ()

    asyncio.run(both())


def test_with_no_app_open_nothing_waits() -> None:
    waits, told = opened()
    waits.connect(watched=lambda: False, changed=told.note)
    found = asyncio.run(waits.measured(ARTIFACT, 1, None))
    assert isinstance(found, Failure)
    assert found.kind == "unavailable"
    assert told.lists == []


def test_before_the_link_is_open_nothing_waits() -> None:
    found = asyncio.run(PageLayouts(CountingIds("w")).measured(ARTIFACT, 1, None))
    assert isinstance(found, Failure)
    assert found.kind == "unavailable"


def test_a_page_nobody_lays_out_ends_in_a_timeout_and_leaves_the_list() -> None:
    waits, _ = opened(wait_s=0.01)
    found = asyncio.run(waits.measured(ARTIFACT, 1, None))
    assert isinstance(found, Failure)
    assert (found.kind, waits.wanted()) == ("timeout", ())


def test_an_app_that_can_not_lay_it_out_says_so() -> None:
    async def answered() -> str | Failure:
        waits, _ = opened()
        wait = asyncio.create_task(waits.measured(ARTIFACT, 1, None))
        await asyncio.sleep(0)
        waits.answer("w-0001", None)
        return await wait

    found = asyncio.run(answered())
    assert isinstance(found, Failure)
    assert found.kind == "unavailable"


def test_a_cancelled_wait_leaves_the_list_and_its_answer_is_dropped() -> None:
    async def cancelled() -> None:
        waits, told = opened()
        wait = asyncio.create_task(waits.measured(ARTIFACT, 1, None))
        await asyncio.sleep(0)
        wait.cancel()
        await asyncio.gather(wait, return_exceptions=True)
        assert wait.cancelled()
        assert waits.wanted() == ()
        waits.answer("w-0001", "late")
        assert told.lists == [("w-0001",), ()]

    asyncio.run(cancelled())

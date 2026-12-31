"""The app reads which pages wait, lays one out, and its answer reaches the caller."""

import asyncio
from pathlib import Path

from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.app.link.page_layouts import page_layout_wanted
from lamplighter.core.page_layouts import PageLayouts
from lamplighter.ports.owner_records import (
    PageLayoutAnswerParams,
    PageLayoutWanted,
    PageLayoutWantedParams,
    PageLayoutWantedReturns,
)
from tests.fake_clock import FakeClock
from tests.link.act_kit import CLIENT, Linked, linked, run

ARTIFACT = "a-00000000000a"


async def _wanted(link: Linked) -> PageLayoutWantedReturns:
    found = await page_layout_wanted(link.context, PageLayoutWantedParams())
    assert isinstance(found, PageLayoutWantedReturns), found
    return found


def test_an_answer_reaches_the_caller_that_waits(tmp_path: Path) -> None:
    waits = PageLayouts(CountingIds("w"))
    waits.connect(watched=lambda: True, changed=lambda: None)
    link = linked(tmp_path, FakeClock(), waits)

    async def play() -> None:
        before = await _wanted(link)
        wait = asyncio.create_task(waits.measured(ARTIFACT, 3, None))
        await asyncio.sleep(0)
        now = await _wanted(link)
        assert now.wanted == (
            PageLayoutWanted(id="w-0001", artifact=ARTIFACT, version=3),
        )
        assert now.rev != before.rev
        params = PageLayoutAnswerParams(
            layout="w-0001", found='{"slides": []}', request_id="req-1"
        )
        answer = await link.runner.run("page_layout.answer", params, CLIENT)
        assert isinstance(answer, dict), answer
        assert await wait == '{"slides": []}'
        assert await _wanted(link) == before
        # The same answer sent again, as after a lost connection, is taken.
        again = await link.runner.run("page_layout.answer", params, CLIENT)
        assert again == answer

    run(play())


def test_where_nothing_can_wait_the_list_is_empty(tmp_path: Path) -> None:
    link = linked(tmp_path, FakeClock())
    assert link.mark("page_layouts")
    assert run(_wanted(link)).wanted == ()

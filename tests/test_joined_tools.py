"""Two tool providers offered as one: each call goes to the one that lists its tool."""

import asyncio
from pathlib import Path

import pytest

from lamplighter.adapters import JobProposals
from lamplighter.adapters.sqlite import SqliteJobStore
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.ports import JsonObject, Plan, ToolResult
from tests.any_page import any_page
from tests.any_skill import any_skill
from tests.fake_clock import FakeClock
from tests.no_places import no_places
from tests.sqlite.helpers import opened
from tests.stub_tools import StubTools
from tests.waiting_clock import JumpingClock

ARGUMENTS: JsonObject = {
    "id": "made-up",
    "once": "2030-01-01 09:00",
    "brief": "Hi.",
    "kept_here": False,
    "outside": False,
    "from_chat": "chat-1",
    "from_run": "run-1",
}


def jobs(store: Path) -> JobProposals:
    return JobProposals(
        store,
        SqliteJobStore(opened(store / "state.db")),
        lambda: "Pacific/Auckland",
        lambda: True,
        lambda kept_here: {},
        any_skill,
        any_page,
        no_places,
        FakeClock(),
    )


def test_the_entries_of_both_are_listed_by_name(tmp_path: Path) -> None:
    joined = JoinedTools(jobs(tmp_path), StubTools(JumpingClock()))
    names = [entry.spec.name for entry in joined.list_tools()]
    assert names == ["current_time", "propose_job", "wait"]


def test_each_call_goes_to_the_provider_that_lists_its_tool(tmp_path: Path) -> None:
    joined = JoinedTools(StubTools(JumpingClock()), jobs(tmp_path))
    assert joined.target("propose_job", ARGUMENTS) == "job:made-up"
    assert joined.target("wait", {}) == "."
    found = asyncio.run(joined.call("propose_job", ARGUMENTS))
    assert found == ToolResult("propose_job is not a read.", True, effect="none")
    timed = asyncio.run(joined.call("current_time", {}))
    assert isinstance(timed, ToolResult) and not timed.is_error

    async def change() -> None:
        plan = await joined.plan("propose_job", ARGUMENTS)
        assert isinstance(plan, Plan) and plan.probe is not None
        applied = await joined.apply("propose_job", ARGUMENTS, plan)
        assert isinstance(applied, ToolResult) and not applied.is_error
        assert await joined.check(plan.probe) is True

    asyncio.run(change())
    # A probe neither knows is answered by none.
    assert asyncio.run(joined.check({"kind": "made-up"})) is None


def test_a_name_both_list_is_refused(tmp_path: Path) -> None:
    clock = JumpingClock()
    with pytest.raises(ValueError, match="two providers list the tool current_time"):
        JoinedTools(StubTools(clock), StubTools(clock))
    with pytest.raises(ValueError, match="propose_job"):
        JoinedTools(jobs(tmp_path), jobs(tmp_path))

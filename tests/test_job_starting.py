"""The `run_job` tool: the row it writes, each refusal, and its question."""

import asyncio
import dataclasses
from datetime import timedelta
from pathlib import Path

import pytest

from lamplighter.app.job_starting import RUN_JOB, RUNNING, STARTED, JobStarts
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.core import job_of, run_turn
from lamplighter.ports import (
    Failure,
    OccurrenceRow,
    Plan,
    RowsQuery,
    ToolCallPart,
    ToolResult,
    job_from_json,
)
from tests.job_tools_kit import JobsBench
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE, asks, of_type
from tests.run_history import SESSION, SPEC, inbound
from tests.stub_tools import StubTools
from tests.waiting_clock import JumpingClock


def planned(tool: JobStarts, job: str) -> Plan | str:
    found = asyncio.run(tool.plan(RUN_JOB, {"job": job}))
    if isinstance(found, Plan):
        return found
    assert isinstance(found, ToolResult) and found.is_error, found
    return found.text


def applied(tool: JobStarts, job: str, plan: Plan | str) -> ToolResult:
    assert isinstance(plan, Plan), plan
    found = asyncio.run(tool.apply(RUN_JOB, {"job": job}, plan))
    assert isinstance(found, ToolResult), found
    return found


def rows(bench: JobsBench, job: str) -> tuple[OccurrenceRow, ...]:
    found = asyncio.run(bench.ledger.page(RowsQuery(job_id=job)))
    assert not isinstance(found, Failure), found
    return found


def test_a_run_by_hand_is_written_for_the_ticker_to_start(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    tool = JobStarts(bench.parts())
    plan = planned(tool, "tide-watch")
    assert isinstance(plan, Plan) and plan.probe is not None and plan.press_is_enough
    assert rows(bench, "tide-watch") == ()
    assert asyncio.run(tool.check(plan.probe)) is False
    found = applied(tool, "tide-watch", plan)
    assert found.text == STARTED.format(id="tide-watch")
    (row,) = rows(bench, "tide-watch")
    assert (row.mode, row.state) == ("by_hand", "running")
    assert row.due_at == "2026-11-26T07:35:12.000Z"
    assert job_from_json(row.job_json) == bench.job("tide-watch")
    assert asyncio.run(tool.check(plan.probe)) is True
    assert asyncio.run(tool.check({"kind": "job_changed"})) is None


def test_a_job_whose_run_is_going_is_not_started_again(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    tool = JobStarts(bench.parts())
    plan = planned(tool, "tide-watch")
    # The run began while the question was open.
    going = bench.row("tide-watch", 25)
    found = applied(tool, "tide-watch", plan)
    assert (found.text, found.effect) == (RUNNING, "none")
    assert planned(tool, "tide-watch") == RUNNING
    assert rows(bench, "tide-watch") == (going,)
    # Another job's run stands in no one's way.
    assert isinstance(planned(tool, "morning-mail"), Plan)


def test_two_runs_in_one_second_take_two_seconds(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    tool = JobStarts(bench.parts())
    applied(tool, "tide-watch", planned(tool, "tide-watch"))
    bench.ended(rows(bench, "tide-watch")[0], "ok")
    applied(tool, "tide-watch", planned(tool, "tide-watch"))
    assert [row.due_at[17:19] for row in rows(bench, "tide-watch")] == ["13", "12"]


def test_only_a_chat_kept_here_can_run_a_job_kept_here(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    found = planned(JobStarts(bench.parts()), "old-letters")
    assert str(found).startswith("No job has the id old-letters.")
    assert isinstance(
        planned(JobStarts(bench.parts("private_run")), "old-letters"), Plan
    )


def test_a_run_that_starts_here_is_kept_here(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    starts: tuple[set[str | None], ...] = (set(), {None})
    for here in starts:
        bench.here = here
        tool = JobStarts(bench.parts())
        applied(tool, "tide-watch", planned(tool, "tide-watch"))
        newest = rows(bench, "tide-watch")[0]
        assert job_of(newest).private is bool(here)
        bench.ended(newest, "ok")


def test_the_run_is_the_plan_s_however_long_the_answer_took(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    tool = JobStarts(bench.parts())
    plan = planned(tool, "tide-watch")
    bench.clock.wall += timedelta(minutes=10)
    applied(tool, "tide-watch", plan)
    assert isinstance(plan, Plan) and plan.probe is not None
    assert asyncio.run(tool.check(plan.probe)) is True


def test_a_run_at_a_set_time_is_not_taken_for_the_one_by_hand(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    tool = JobStarts(bench.parts())
    due = bench.row("tide-watch", 25).due_at
    plan = planned(tool, "morning-mail")
    assert isinstance(plan, Plan) and plan.probe is not None
    probe = {**plan.probe, "job": "tide-watch", "at": due}
    assert asyncio.run(tool.check(probe)) is False


def test_a_run_is_found_among_all_that_came_after_it(tmp_path: Path) -> None:
    # As after a kill and a long stop, when each missed time gets a row.
    bench = JobsBench(tmp_path)
    tool = JobStarts(bench.parts())
    plan = planned(tool, "tide-watch")
    applied(tool, "tide-watch", plan)
    (first,) = rows(bench, "tide-watch")
    later = [
        dataclasses.replace(
            first,
            key=f"tide-watch@{n}",
            due_at=f"2026-11-27T{n}:00.000Z",
            mode="on_time",
        )
        for n in (
            f"{hour:02}:{minute:02}" for hour in range(6) for minute in range(0, 60, 5)
        )
    ]
    asyncio.run(bench.ledger.record_tick(tuple(later), {}, ()))
    assert isinstance(plan, Plan) and plan.probe is not None
    assert asyncio.run(tool.check(plan.probe)) is True


@pytest.mark.parametrize(("outside", "needs"), [(False, None), (True, "outside_text")])
def test_a_run_asks_first_and_a_press_is_enough_in_a_clean_chat(
    tmp_path: Path, outside: bool, needs: str | None
) -> None:
    bench = JobsBench(tmp_path)
    clock = JumpingClock()
    tools = JoinedTools(StubTools(clock), JobStarts(bench.parts()))
    call = asks(ToolCallPart(id="c1", name=RUN_JOB, arguments={"job": "tide-watch"}))
    loop = in_memory(ModelByRequest(in_order(call, DONE)), clock, tools)
    # As the settings that come with Lamplighter: no rule allows such a change.
    reads = tuple(rule for rule in SPEC.rules if rule.action_class == "read")

    async def body() -> None:
        said = dataclasses.replace(inbound("m1", "Run it now."), outside=outside)
        accepted = await loop.inbox.accept(said)
        assert not isinstance(accepted, Failure), accepted
        await run_turn(SESSION, dataclasses.replace(SPEC, rules=reads), loop.deps)
        (asked,) = of_type(await loop.events(SESSION), "approval_asked")
        assert asked.payload["code_reason"] == needs

    asyncio.run(body())
    assert rows(bench, "tide-watch") == ()


def test_a_run_replies_on_the_mac_while_no_phone_is_paired(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    for paired, place in ((True, "telegram"), (False, "terminal")):
        bench.phone_paired = paired
        tool = JobStarts(bench.parts())
        applied(tool, "tide-watch", planned(tool, "tide-watch"))
        newest = rows(bench, "tide-watch")[0]
        assert newest.deliver_to == place
        # The job keeps its choice for a phone paired later.
        assert job_of(newest).channel == "telegram"
        bench.ended(newest, "ok")

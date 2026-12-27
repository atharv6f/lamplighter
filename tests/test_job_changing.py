"""The `change_job` tool: what it writes to jobs.toml, its refusals and question."""

import asyncio
import dataclasses
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.app.job_changing import (
    BRIEF_STAYS_PRIVATE,
    CHANGE_JOB,
    CHECK_TAKEN_OFF,
    MOVED,
    NO_SUCH_ACCOUNT,
    NOT_CLEAN,
    NOTHING_NEW,
    REST_KEPT,
    TIME_PASSED,
    JobChanges,
)
from lamplighter.app.jobs_file_lock import JOBS_FILE
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.core import run_turn
from lamplighter.core.harness_texts import SHOWN_HAS_CHANGED
from lamplighter.core.job_change import DAYS_UNSAID, NO_TIMES, NOT_WRITABLE
from lamplighter.ports import (
    CLAIMS,
    Event,
    Failure,
    JsonObject,
    JsonValue,
    Plan,
    ToolCallPart,
    ToolResult,
    job_from_json,
    utc_text,
)
from tests.job_tools_kit import JOBS, JobsBench
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE, asks, of_type, typed
from tests.run_history import SESSION, SPEC, inbound
from tests.stub_tools import StubTools
from tests.waiting_clock import JumpingClock

MARKS: JsonObject = {"private": False, "outside": False}


def planned(tool: JobChanges, job: str, **fields: JsonValue) -> Plan | str:
    """Plan the change, and give the plan or the words that refuse it."""
    arguments = {**MARKS, "job": job, **fields}
    found = asyncio.run(tool.plan(CHANGE_JOB, arguments))
    if isinstance(found, Plan):
        return found
    assert isinstance(found, ToolResult) and found.is_error, found
    return found.text


def changed(tool: JobChanges, job: str, **fields: JsonValue) -> str:
    """Plan and apply the change, and give what the model is told."""
    plan = planned(tool, job, **fields)
    assert isinstance(plan, Plan), plan
    arguments = {**MARKS, "job": job, **fields}
    found = asyncio.run(tool.apply(CHANGE_JOB, arguments, plan))
    assert isinstance(found, ToolResult) and found.effect == "done", found
    assert plan.probe is not None
    assert asyncio.run(tool.check(plan.probe)) is True
    return found.text


def test_new_times_keep_the_days_and_every_other_line(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    before = bench.job("morning-mail")
    told = changed(JobChanges(bench.parts()), "morning-mail", times=["07:15"])
    assert bench.job("morning-mail") == dataclasses.replace(before, times=("07:15",))
    assert told == (
        "Changed job morning-mail. It runs at 07:15 on mon, fri"
        " (America/Los_Angeles). Next: Fri 2026-11-27 07:15. " + REST_KEPT
    )
    lines = JOBS.splitlines()
    lines.remove('times = ["08:30"]')
    assert set(lines) <= set(bench.text().splitlines())


def test_each_field_changes_alone(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    tool = JobChanges(bench.parts())
    changed(tool, "morning-mail", days=["sun"])
    assert bench.job("morning-mail").days == ("sun",)
    changed(tool, "morning-mail", brief="Say which mail needs a reply.")
    changed(tool, "morning-mail", accounts=["notes"])
    changed(tool, "morning-mail", every_minutes=60)
    job = bench.job("morning-mail")
    assert job.brief == "Say which mail needs a reply."
    assert job.connector_tools == ("notes__find",)
    assert (job.every_minutes, job.times, job.days) == (60, None, None)
    changed(tool, "morning-mail", accounts=[])
    assert bench.job("morning-mail").connector_tools == ()
    changed(tool, "morning-mail", once="2026-12-01 09:00")
    assert bench.job("morning-mail").once == "2026-12-01 09:00"


def test_a_job_is_given_a_skill_and_has_it_taken_away_again(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    tool = JobChanges(bench.parts())
    changed(tool, "morning-mail", skill="weekly-report")
    assert bench.job("morning-mail").skill == "weekly-report"
    # Another change leaves it.
    changed(tool, "morning-mail", days=["mon"])
    assert bench.job("morning-mail").skill == "weekly-report"
    changed(tool, "morning-mail", skill="")
    assert bench.job("morning-mail").skill is None


def test_a_job_is_not_given_a_skill_that_is_not_in_use(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    assert planned(JobChanges(bench.parts()), "morning-mail", skill="report") == (
        "No skill named report is in use. The ones in use: trips, weekly-report."
    )
    bench.skills = set()
    assert planned(JobChanges(bench.parts()), "morning-mail", skill="report") == (
        "No skill named report is in use. The ones in use: none."
    )


def test_a_failure_to_read_the_skills_is_given_as_it_is(tmp_path: Path) -> None:
    down = Failure(kind="unavailable", effect="none", message="x", source="test")

    async def unread(name: str) -> Failure:
        return down

    parts = dataclasses.replace(JobsBench(tmp_path).parts(), skill_problem=unread)
    arguments = {**MARKS, "job": "morning-mail", "skill": "trips"}
    assert asyncio.run(JobChanges(parts).plan(CHANGE_JOB, arguments)) == down


def test_a_pause_is_dated_and_turning_it_back_on_leaves_the_file_as_it_was(
    tmp_path: Path,
) -> None:
    bench = JobsBench(tmp_path)
    tool = JobChanges(bench.parts())
    plan = planned(tool, "tide-watch", paused=True)
    # The yes comes a while after the plan, and the plan's time is kept.
    bench.clock.wall += timedelta(minutes=5)
    assert isinstance(plan, Plan) and plan.probe is not None
    arguments = {**MARKS, "job": "tide-watch", "paused": True}
    found = asyncio.run(tool.apply(CHANGE_JOB, arguments, plan))
    assert isinstance(found, ToolResult)
    assert "It is paused" in found.text
    job = bench.job("tide-watch")
    assert (job.enabled, job.paused_at) == (False, "2026-11-26T07:35:12.345Z")
    assert asyncio.run(tool.check(plan.probe)) is True
    changed(tool, "tide-watch", paused=False)
    assert bench.text() == JOBS


def test_only_a_pause_alone_is_left_to_a_press(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    tool = JobChanges(bench.parts())

    def press(**fields: JsonValue) -> bool:
        plan = planned(tool, "tide-watch", **fields)
        assert isinstance(plan, Plan), plan
        return plan.press_is_enough

    assert press(paused=True)
    assert not press(paused=True, brief="Something else.")
    assert not press(every_minutes=60)
    changed(tool, "tide-watch", paused=True)
    assert not press(paused=False)


def test_the_plan_shows_the_job_as_it_is_and_as_it_would_be(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    plan = planned(JobChanges(bench.parts()), "tide-watch", every_minutes=60)
    assert isinstance(plan, Plan) and plan.whole is not None
    before, zone = job_from_json(str(plan.whole["replaces"]))
    after, _ = job_from_json(str(plan.whole["job"]))
    assert (before.every_minutes, after.every_minutes) == (30, 60)
    assert before == bench.job("tide-watch") and zone == "America/Los_Angeles"
    # Planning writes nothing.
    assert bench.text() == JOBS


@pytest.mark.parametrize(
    ("job", "fields", "why"),
    [
        ("tide-watch", {"every_minutes": 30}, NOTHING_NEW),
        ("tide-watch", {"paused": False}, NOTHING_NEW),
        ("tide-watch", {}, NOTHING_NEW),
        ("tide-watch", {"times": ["09:00"]}, DAYS_UNSAID),
        ("tide-watch", {"days": ["mon"]}, NO_TIMES),
        ("tide-watch", {"once": "2026-11-20 09:00"}, TIME_PASSED),
        ("morning-mail", {"times": [9]}, NOT_WRITABLE),
        (
            "morning-mail",
            {"accounts": ["chat"]},
            NO_SUCH_ACCOUNT.format(name="chat", others="mail, notes"),
        ),
    ],
)
def test_a_change_that_would_do_nothing_or_is_not_clear_is_refused(
    tmp_path: Path, job: str, fields: JsonObject, why: str
) -> None:
    bench = JobsBench(tmp_path)
    assert planned(JobChanges(bench.parts()), job, **fields) == why
    assert bench.text() == JOBS


def test_the_file_s_own_rules_refuse_a_change_in_their_words(tmp_path: Path) -> None:
    tool = JobChanges(JobsBench(tmp_path).parts())
    assert "every_minutes" in str(planned(tool, "tide-watch", every_minutes=7))
    both = planned(tool, "tide-watch", every_minutes=60, once="2026-12-01 09:00")
    assert "exactly one of" in str(both)


def test_an_ordinary_chat_cannot_change_a_private_job(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    ordinary = JobChanges(bench.parts())
    found = planned(ordinary, "old-letters", paused=True)
    assert str(found).startswith("No job has the id old-letters.")
    private: JsonObject = {"private": True}
    changed(
        JobChanges(bench.parts("private_run")), "old-letters", paused=True, **private
    )
    assert not bench.job("old-letters").enabled


def test_a_private_chat_s_words_never_reach_a_job_that_is_not_private(
    tmp_path: Path,
) -> None:
    bench = JobsBench(tmp_path)
    tool = JobChanges(bench.parts("private_run"))
    found = planned(tool, "tide-watch", brief="Hers is 14.", private=True)
    assert found == BRIEF_STAYS_PRIVATE
    # When it runs says nothing of the chat.
    changed(tool, "tide-watch", every_minutes=60, private=True)


def test_a_brief_written_after_outside_text_marks_the_job(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    tool = JobChanges(bench.parts())
    changed(tool, "tide-watch", every_minutes=60, outside=True)
    assert not bench.job("tide-watch").outside
    changed(tool, "tide-watch", brief="Something else.", outside=True)
    assert bench.job("tide-watch").outside
    # Once marked it stays so, whoever writes the next brief.
    changed(tool, "tide-watch", brief="Something of mine.")
    assert bench.job("tide-watch").outside


def test_a_new_brief_takes_off_the_check_made_for_the_old_one(tmp_path: Path) -> None:
    has_check = JOBS.replace(
        "every_minutes = 30", 'every_minutes = 30\ncheck = "tides"'
    )
    bench = JobsBench(tmp_path, has_check)
    tool = JobChanges(bench.parts())
    told = changed(tool, "tide-watch", every_minutes=60)
    assert bench.job("tide-watch").check == "tides"
    assert CHECK_TAKEN_OFF not in told
    plan = planned(tool, "tide-watch", brief="Say when the made-up ferry leaves.")
    # The question shows it, so the yes is for that too.
    assert isinstance(plan, Plan) and plan.whole is not None
    assert job_from_json(str(plan.whole["job"]))[0].check == CLAIMS
    told = changed(tool, "tide-watch", brief="Say when the made-up ferry leaves.")
    assert bench.job("tide-watch").check == CLAIMS
    assert told.endswith(f"{CHECK_TAKEN_OFF} {REST_KEPT}")
    # A job with no check of its own has none to lose.
    assert CHECK_TAKEN_OFF not in changed(tool, "tide-watch", brief="Say when.")


def test_a_job_changed_since_the_plan_is_left_as_it_is(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    tool = JobChanges(bench.parts())
    plan = planned(tool, "tide-watch", every_minutes=60)
    assert isinstance(plan, Plan) and plan.probe is not None
    assert asyncio.run(tool.check(plan.probe)) is False
    yours = JOBS.replace("the made-up tide turns", "the tide is high")
    (tmp_path / JOBS_FILE).write_text(yours)
    arguments: JsonObject = {**MARKS, "job": "tide-watch", "every_minutes": 60}
    found = asyncio.run(tool.apply(CHANGE_JOB, arguments, plan))
    assert isinstance(found, ToolResult)
    assert (found.text, found.effect) == (MOVED, "none")
    assert bench.text() == yours
    # Neither the job before nor the one after, so nothing can be said.
    assert asyncio.run(tool.check(plan.probe)) is None
    assert asyncio.run(tool.check({"kind": "job_in_file"})) is None


def test_a_file_that_would_lose_other_lines_is_left_as_it_is(tmp_path: Path) -> None:
    text = JOBS.replace(
        '"Say when the made-up tide turns."', '"""Look.\nevery_minutes = 5\n"""'
    )
    bench = JobsBench(tmp_path, text)
    tool = JobChanges(bench.parts())
    plan = planned(tool, "tide-watch", every_minutes=60)
    assert isinstance(plan, Plan)
    arguments: JsonObject = {**MARKS, "job": "tide-watch", "every_minutes": 60}
    found = asyncio.run(tool.apply(CHANGE_JOB, arguments, plan))
    assert isinstance(found, ToolResult) and found.text == NOT_CLEAN
    assert bench.text() == text


def test_a_drive_that_refuses_is_a_failure(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    tool = JobChanges(bench.parts())
    plan = planned(tool, "tide-watch", every_minutes=60)
    assert isinstance(plan, Plan)
    (tmp_path / f"{JOBS_FILE}.lock").mkdir()
    arguments: JsonObject = {**MARKS, "job": "tide-watch", "every_minutes": 60}
    found = asyncio.run(tool.apply(CHANGE_JOB, arguments, plan))
    assert isinstance(found, Failure) and found.kind == "unavailable"


def asked_in_a_run(
    bench: JobsBench, outside: bool, **fields: JsonValue
) -> tuple[Event, ...]:
    """Run a chat whose model changes tide-watch, up to its question."""
    clock = JumpingClock()
    tools = JoinedTools(StubTools(clock), JobChanges(bench.parts()))
    arguments: JsonObject = {"job": "tide-watch", **fields}
    call: ScriptedReply = asks(
        ToolCallPart(id="c1", name=CHANGE_JOB, arguments=arguments)
    )
    loop = in_memory(ModelByRequest(in_order(call, DONE)), clock, tools)

    async def body() -> tuple[Event, ...]:
        said = dataclasses.replace(inbound("m1", "Change it."), outside=outside)
        accepted = await loop.inbox.accept(said)
        assert not isinstance(accepted, Failure), accepted
        await run_turn(SESSION, SPEC, loop.deps)
        return await loop.events(SESSION)

    return asyncio.run(body())


@pytest.mark.parametrize(
    ("outside", "fields", "needs"),
    [
        (False, {"paused": True}, None),
        (False, {"every_minutes": 60}, "standing_change"),
        (True, {"paused": True}, "outside_text"),
    ],
)
def test_a_change_always_asks_and_only_a_clean_pause_takes_a_press(
    tmp_path: Path, outside: bool, fields: JsonObject, needs: str | None
) -> None:
    bench = JobsBench(tmp_path)
    events = asked_in_a_run(bench, outside, **fields)
    (asked,) = of_type(events, "approval_asked")
    assert asked.payload["code_reason"] == needs
    assert bench.text() == JOBS


def after_a_yes(
    bench: JobsBench, meanwhile: Callable[[], object], **fields: JsonValue
) -> tuple[str, str]:
    """Say yes to a change of morning-mail, and give what the model and you are told.

    `meanwhile` happens while the question is open.
    """
    clock = JumpingClock()
    tools = JoinedTools(StubTools(clock), JobChanges(bench.parts()))
    arguments: JsonObject = {"job": "morning-mail", **fields}
    call = asks(ToolCallPart(id="c1", name=CHANGE_JOB, arguments=arguments))
    loop = in_memory(ModelByRequest(in_order(call, DONE)), clock, tools)

    async def body() -> tuple[Event, ...]:
        for said in ("Change it.", "yes"):
            now = utc_text(clock.now())
            accepted = await loop.inbox.accept(typed(said, said, now))
            assert not isinstance(accepted, Failure), accepted
            await run_turn(SESSION, SPEC, loop.deps)
            if said != "yes":
                meanwhile()
        return await loop.events(SESSION)

    events = asyncio.run(body())
    (asked,) = of_type(events, "approval_asked")
    (result,) = of_type(events, "tool_result")
    return str(result.payload["text"]), str(asked.payload["whole"])


def test_a_yes_saves_the_job_the_question_showed(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    # A pause is dated by the yes, so the time that passes doesn't matter.
    passes = timedelta(minutes=5)

    def later() -> None:
        bench.clock.wall += passes

    told, _ = after_a_yes(bench, later, paused=True)
    assert told.startswith("Changed job morning-mail.")
    assert bench.job("morning-mail").paused_at == utc_text(bench.clock.now())


def test_a_yes_saves_nothing_once_the_job_is_another(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    yours = JOBS.replace("Leave out newsletters.", "Keep it short.")
    file = tmp_path / JOBS_FILE
    told, whole = after_a_yes(bench, lambda: file.write_text(yours), times=["07:00"])
    assert told == SHOWN_HAS_CHANGED and "newsletters" in whole
    assert bench.text() == yours


def test_a_yes_saves_no_tool_an_account_got_since_the_question(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    more = {"mail": ("mail__draft", "mail__find", "mail__send")}
    told, whole = after_a_yes(
        bench, lambda: bench.accounts.update(more), paused=True, accounts=["mail"]
    )
    assert told == SHOWN_HAS_CHANGED and "mail__send" not in whole
    assert bench.text() == JOBS


def test_an_account_that_grew_since_the_plan_changes_nothing(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    tool = JobChanges(bench.parts())
    plan = planned(tool, "tide-watch", accounts=["notes"])
    assert isinstance(plan, Plan)
    bench.accounts["notes"] = ("notes__find", "notes__write")
    arguments: JsonObject = {**MARKS, "job": "tide-watch", "accounts": ["notes"]}
    found = asyncio.run(tool.apply(CHANGE_JOB, arguments, plan))
    assert isinstance(found, ToolResult) and found.text == MOVED
    assert bench.text() == JOBS


def test_a_change_refused_by_its_plan_asks_nothing(tmp_path: Path) -> None:
    events = asked_in_a_run(JobsBench(tmp_path), False, every_minutes=30)
    assert of_type(events, "approval_asked") == []
    (result,) = of_type(events, "tool_result")
    assert NOTHING_NEW in str(result.payload["text"])


def test_a_job_is_given_an_account_by_its_own_privacy_and_not_the_chat_s(
    tmp_path: Path,
) -> None:
    bench = JobsBench(tmp_path)
    bench.private_accounts["diary"] = ("diary__find",)
    tool = JobChanges(bench.parts("private_run"))
    refusal = planned(tool, "morning-mail", accounts=["diary"])
    assert isinstance(refusal, str) and refusal.startswith("No account named diary")
    changed(tool, "old-letters", accounts=["diary"])
    assert bench.job("old-letters").connector_tools == ("diary__find",)

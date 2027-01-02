"""The `change_job` tool: what it saves, its refusals and question."""

import asyncio
import dataclasses
from collections.abc import Awaitable, Callable
from datetime import timedelta
from pathlib import Path

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.adapters.sqlite import SqliteJobStore
from lamplighter.app.job_changing import (
    CHANGE_JOB,
    CHECK_TAKEN_OFF,
    LAST_DAY_PASSED,
    MOVED,
    NEXT_RUN_ON,
    NO_SUCH_ACCOUNT,
    NOTHING_NEW,
    REST_KEPT,
    TIME_PASSED,
    JobChanges,
)
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.core import run_turn
from lamplighter.core.harness_texts import SHOWN_HAS_CHANGED, TAKES_A_YES_NOW
from lamplighter.core.job_change import DAYS_UNSAID, NO_TIMES, SEVERAL_TIMES
from lamplighter.core.kept_artifact import NO_SUCH
from lamplighter.core.link.proposed_job import proposed_job
from lamplighter.core.model_called import NOT_ONE_MODEL
from lamplighter.core.run_spec import RunSpec
from lamplighter.ports import (
    CLAIMS,
    AtTimes,
    Event,
    Every,
    Failure,
    JobPut,
    JsonObject,
    JsonValue,
    Once,
    OnEmail,
    Plan,
    ScheduledJob,
    ToldLine,
    ToolCallPart,
    ToolResult,
    Until,
    job_fields,
    job_from_json,
    own_change_of,
    told_text,
    utc_text,
)
from scripts.made_up_jobs import set_jobs
from tests.job_tools_kit import JobsBench
from tests.ladder_kit import on_this_mac
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE, asks, of_type, typed
from tests.run_history import SESSION, inbound
from tests.skill_kit import ASKS_FIRST, WITH_UNDO
from tests.stub_tools import StubTools
from tests.test_coding_spec import HANDLE
from tests.waiting_clock import JumpingClock

MARKS: JsonObject = {
    "kept_here": False,
    "outside": False,
    "from_chat": "chat-1",
    "from_run": "run-1",
}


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


def applied(tool: JobChanges, **fields: JsonValue) -> ToolResult | Failure:
    """Plan and apply a change of tide-watch, whatever comes of it."""
    plan = planned(tool, "tide-watch", **fields)
    assert isinstance(plan, Plan), plan
    arguments = {**MARKS, "job": "tide-watch", **fields}
    return asyncio.run(tool.apply(CHANGE_JOB, arguments, plan))


def with_words(job: ScheduledJob, text: str) -> ScheduledJob:
    return dataclasses.replace(job, told=(ToldLine(text),))


class RefusingPut(SqliteJobStore):
    """The bench's store, but for a save, which it refuses with `failure`."""

    def __init__(self, bench: JobsBench, failure: Failure) -> None:
        super().__init__(bench.connection)
        self._failure = failure

    async def put(self, put: JobPut, at: str) -> None | Failure:
        del put, at
        return self._failure


def test_new_times_keep_the_days_and_every_other_job(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    before, others = bench.job("morning-mail"), bench.jobs()[1:]
    told = changed(JobChanges(bench.parts()), "morning-mail", times=["07:15"])
    assert bench.job("morning-mail") == dataclasses.replace(
        before, starts=(AtTimes(("07:15",), ("mon", "fri")),)
    )
    assert told == (
        "Changed job morning-mail. It runs at 07:15 on mon, fri"
        " (America/Los_Angeles). Next: Fri 2026-11-27 07:15. " + REST_KEPT
    )
    assert bench.jobs()[1:] == others


def test_each_field_changes_alone(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    tool = JobChanges(bench.parts())
    changed(tool, "morning-mail", days=["sun"])
    assert bench.job("morning-mail").starts == (AtTimes(("08:30",), ("sun",)),)
    changed(tool, "morning-mail", brief="Say which mail needs a reply.")
    changed(tool, "morning-mail", accounts=["notes"])
    changed(tool, "morning-mail", every_minutes=60)
    job = bench.job("morning-mail")
    assert told_text(job) == "Say which mail needs a reply."
    assert job.connector_tools == ("notes__find",)
    assert job.starts == (Every(60),)
    changed(tool, "morning-mail", accounts=[])
    assert bench.job("morning-mail").connector_tools == ()
    changed(tool, "morning-mail", once="2026-12-01 09:00")
    assert bench.job("morning-mail").starts == (Once("2026-12-01 09:00"),)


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


def test_a_job_is_given_a_page_to_keep_and_has_it_taken_away(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    tool, page = JobChanges(bench.parts()), "a-0123456789ab"
    plan = planned(tool, "morning-mail", page=page)
    assert isinstance(plan, Plan) and plan.whole is not None
    assert plan.whole["page"] == "Training log"
    changed(tool, "morning-mail", page=page)
    # A page that is gone since stands in the way of no other change.
    bench.pages = set()
    changed(tool, "morning-mail", days=["mon"])
    assert bench.job("morning-mail").keeps == page
    changed(tool, "morning-mail", page="")
    assert bench.job("morning-mail").keeps is None
    assert planned(tool, "morning-mail", page=page) == NO_SUCH.format(id=page)


def test_a_failure_to_read_the_skills_is_given_as_it_is(tmp_path: Path) -> None:
    down = Failure(kind="unavailable", effect="none", message="x", source="test")

    async def unread(name: str, kept_here: bool) -> Failure:
        return down

    parts = dataclasses.replace(JobsBench(tmp_path).parts(), skill_problem=unread)
    arguments = {**MARKS, "job": "morning-mail", "skill": "trips"}
    assert asyncio.run(JobChanges(parts).plan(CHANGE_JOB, arguments)) == down


def test_a_pause_is_dated_and_turning_it_back_on_leaves_it_as_it_was(
    tmp_path: Path,
) -> None:
    bench = JobsBench(tmp_path)
    before = bench.jobs()
    tool = JobChanges(bench.parts())
    plan = planned(tool, "tide-watch", paused=True)
    # The yes comes a while after the plan, and the plan's time is kept.
    bench.clock.wall += timedelta(minutes=5)
    assert isinstance(plan, Plan) and plan.probe is not None
    arguments = {**MARKS, "job": "tide-watch", "paused": True}
    found = asyncio.run(tool.apply(CHANGE_JOB, arguments, plan))
    assert isinstance(found, ToolResult)
    assert "PAUSED" in found.text
    assert bench.job("tide-watch").paused_at == "2026-11-26T07:35:12.345Z"
    assert asyncio.run(tool.check(plan.probe)) is True
    changed(tool, "tide-watch", paused=False)
    assert bench.jobs() == before


def test_a_job_whose_pause_ran_out_can_be_paused_again(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    lapsed = dataclasses.replace(
        bench.job("tide-watch"),
        paused_at="2026-11-01T09:00:00.000Z",
        paused_until="2026-11-05",
    )
    bench.save(lapsed)
    tool = JobChanges(bench.parts())
    first = planned(tool, "tide-watch", paused=True)
    # Your yes comes later, and the plan made again then shows the same.
    bench.clock.wall += timedelta(minutes=5)
    again = planned(tool, "tide-watch", paused=True)
    assert isinstance(first, Plan) and isinstance(again, Plan)
    assert first.whole == again.whole
    assert first.press_is_enough


def test_a_job_that_is_paused_or_over_can_be_given_new_times(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    mail = bench.job("morning-mail")
    at = "2026-11-20T09:00:00.000Z"
    for off in (
        dataclasses.replace(mail, paused_at=at),
        dataclasses.replace(mail, ended_at=at),
    ):
        bench.save(off)
        changed(JobChanges(bench.parts()), "morning-mail", times=["07:15"])
        now = bench.job("morning-mail")
        assert now == dataclasses.replace(
            off, starts=(AtTimes(("07:15",), ("mon", "fri")),)
        )


def test_a_chat_does_not_take_a_last_day_away_unsaid(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    over = dataclasses.replace(bench.job("tide-watch"), until=Until("2026-11-20", None))
    bench.save(over)
    found = planned(JobChanges(bench.parts()), "tide-watch", paused=False)
    assert found == LAST_DAY_PASSED.format(day="2026-11-20")
    # A last day still to come stays as it is.
    bench.save(
        dataclasses.replace(
            over, until=Until("2026-12-20", None), ended_at="2026-11-20T09:00:00.000Z"
        )
    )
    changed(JobChanges(bench.parts()), "tide-watch", paused=False)
    assert bench.job("tide-watch").until == Until("2026-12-20", None)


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
    before = job_from_json(str(plan.whole["replaces"]))
    after = job_from_json(str(plan.whole["job"]))
    assert after == dataclasses.replace(before, starts=(Every(60),))
    # Planning writes nothing.
    assert before == bench.job("tide-watch")


@pytest.mark.parametrize(
    ("job", "fields", "why"),
    [
        ("tide-watch", {"every_minutes": 30}, NOTHING_NEW),
        ("tide-watch", {"paused": False}, NOTHING_NEW),
        ("tide-watch", {}, NOTHING_NEW),
        ("tide-watch", {"times": ["09:00"]}, DAYS_UNSAID),
        ("tide-watch", {"days": ["mon"]}, NO_TIMES),
        ("tide-watch", {"once": "2026-11-20 09:00"}, TIME_PASSED),
        (
            "morning-mail",
            {"times": [9]},
            "The job can't be so: times must be a list of 1 to 24 different times"
            " HH:MM, 00:00 to 23:59.",
        ),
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
    before = bench.jobs()
    assert planned(JobChanges(bench.parts()), job, **fields) == why
    assert bench.jobs() == before


def test_the_rules_of_every_job_refuse_a_change_in_their_words(tmp_path: Path) -> None:
    tool = JobChanges(JobsBench(tmp_path).parts())
    assert "every_minutes" in str(planned(tool, "tide-watch", every_minutes=7))
    both = planned(tool, "tide-watch", every_minutes=60, once="2026-12-01 09:00")
    assert "only one of" in str(both)


def test_only_a_chat_kept_here_can_change_a_job_kept_here(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    ordinary = JobChanges(bench.parts())
    found = planned(ordinary, "old-letters", paused=True)
    assert str(found).startswith("No job has the id old-letters.")
    kept_here: JsonObject = {"kept_here": True}
    changed(
        JobChanges(bench.parts("kept_run")), "old-letters", paused=True, **kept_here
    )
    assert bench.job("old-letters").paused_at is not None


def test_words_from_a_chat_kept_here_go_out_with_a_job_only_by_your_yes(
    tmp_path: Path,
) -> None:
    bench = JobsBench(tmp_path)
    tool = JobChanges(bench.parts("kept_run"))
    for words in ({"brief": "Hers is 14."}, {"name": "Hers is 14"}):
        plan = planned(tool, "tide-watch", kept_here=True, **words)
        # The question says that they leave this Mac, and is never a mere press.
        assert isinstance(plan, Plan) and plan.whole is not None, plan
        assert plan.whole["sends_out"] is True and not plan.press_is_enough
        # With no undo it is never made without that yes.
        assert plan.undo is None
    changed(tool, "tide-watch", brief="Hers is 14.", kept_here=True)
    job = bench.job("tide-watch")
    assert not job.kept_here and job.sent_out_at == utc_text(bench.clock.now())


def test_a_change_with_no_words_of_the_chat_asks_nothing_of_them(
    tmp_path: Path,
) -> None:
    bench = JobsBench(tmp_path)
    tool = JobChanges(bench.parts("kept_run"))
    # When it runs says nothing of the chat.
    plan = planned(tool, "tide-watch", every_minutes=60, kept_here=True)
    assert isinstance(plan, Plan) and plan.whole is not None
    assert plan.whole["sends_out"] is False
    changed(tool, "tide-watch", every_minutes=60, kept_here=True)
    job = bench.job("tide-watch")
    assert not job.kept_here and job.sent_out_at is None


def test_a_job_that_starts_here_is_kept_with_the_words_it_is_given(
    tmp_path: Path,
) -> None:
    bench = JobsBench(tmp_path)
    bench.here = {None}
    tool = JobChanges(bench.parts("kept_run"))
    plan = planned(tool, "tide-watch", brief="Hers is 14.", kept_here=True)
    assert isinstance(plan, Plan) and plan.whole is not None
    assert plan.whole["sends_out"] is False
    changed(tool, "tide-watch", brief="Hers is 14.", kept_here=True)
    assert bench.job("tide-watch").kept_here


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
    bench = JobsBench(tmp_path)
    bench.save(dataclasses.replace(bench.job("tide-watch"), check="tides"))
    tool = JobChanges(bench.parts())
    told = changed(tool, "tide-watch", every_minutes=60)
    assert bench.job("tide-watch").check == "tides"
    assert CHECK_TAKEN_OFF not in told
    plan = planned(tool, "tide-watch", brief="Say when the made-up ferry leaves.")
    # The question shows it, so the yes is for that too.
    assert isinstance(plan, Plan) and plan.whole is not None
    assert job_from_json(str(plan.whole["job"])).check == CLAIMS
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
    yours = with_words(bench.job("tide-watch"), "Say when the tide is high.")
    bench.save(yours)
    arguments: JsonObject = {**MARKS, "job": "tide-watch", "every_minutes": 60}
    found = asyncio.run(tool.apply(CHANGE_JOB, arguments, plan))
    assert isinstance(found, ToolResult)
    assert (found.text, found.effect) == (MOVED, "none")
    assert bench.jobs() == (yours,)
    # Neither the job before nor the one after, so nothing can be said.
    assert asyncio.run(tool.check(plan.probe)) is None
    assert asyncio.run(tool.check({"kind": "job_saved"})) is None


def test_a_job_changed_as_it_is_saved_is_left_as_it_is(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    before = bench.jobs()
    # Yours comes after the tool read the job, and before it saves its own.
    moved = Failure("conflict", "none", "changed since", "test")
    parts = dataclasses.replace(bench.parts(), saved=RefusingPut(bench, moved))
    tool = JobChanges(parts)
    found = applied(tool, every_minutes=60)
    assert isinstance(found, ToolResult) and (found.text, found.is_error) == (
        MOVED,
        True,
    )
    assert bench.jobs() == before


def test_a_store_that_refuses_is_a_failure(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    full = Failure("unavailable", "none", "The disk is full.", "test")
    parts = dataclasses.replace(bench.parts(), saved=RefusingPut(bench, full))
    assert applied(JobChanges(parts), every_minutes=60) == full


def asked_in_a_run(
    bench: JobsBench, outside: bool, **fields: JsonValue
) -> tuple[Event, ...]:
    """Run a chat whose model changes tide-watch, up to its question."""
    return chat_that_changes(bench, fields, outside=outside)


def chat_that_changes(
    bench: JobsBench,
    fields: JsonObject,
    spec: RunSpec = WITH_UNDO,
    changes: JobChanges | None = None,
    outside: bool = False,
) -> tuple[Event, ...]:
    """Run a chat whose model changes tide-watch, up to its question."""
    clock = JumpingClock()
    asker = "kept_run" if spec.kept_here else "run"
    changes = changes or JobChanges(bench.parts(asker))
    tools = JoinedTools(StubTools(clock), changes)
    arguments: JsonObject = {"job": "tide-watch", **fields}
    call: ScriptedReply = asks(
        ToolCallPart(id="c1", name=CHANGE_JOB, arguments=arguments)
    )
    loop = in_memory(ModelByRequest(in_order(call, DONE)), clock, tools)

    async def body() -> tuple[Event, ...]:
        said = dataclasses.replace(inbound("m1", "Change it."), outside=outside)
        accepted = await loop.inbox.accept(said)
        assert not isinstance(accepted, Failure), accepted
        await run_turn(SESSION, spec, loop.deps)
        return await loop.events(SESSION)

    return asyncio.run(body())


KEPT = on_this_mac(WITH_UNDO, kept_here=True)


@pytest.mark.parametrize("fields", [{"brief": "Hers is 14."}, {"every_minutes": 60}])
def test_a_chat_kept_here_changes_a_job_that_runs_here_at_once(
    tmp_path: Path, fields: JsonObject
) -> None:
    bench = JobsBench(tmp_path)
    bench.here = {None}
    before = bench.job("tide-watch")
    events = chat_that_changes(bench, fields, KEPT)
    assert of_type(events, "approval_asked") == []
    assert bench.job("tide-watch") != before


def test_a_chat_kept_here_asks_before_its_words_go_out_with_a_job(
    tmp_path: Path,
) -> None:
    bench = JobsBench(tmp_path)
    before = bench.jobs()
    events = chat_that_changes(bench, {"brief": "Hers is 14."}, KEPT)
    (asked,) = of_type(events, "approval_asked")
    assert asked.payload["rule_id"] == "standing_change"
    assert bench.jobs() == before
    # When the job runs says nothing of the chat, so that goes ahead.
    events = chat_that_changes(bench, {"every_minutes": 60}, KEPT)
    assert of_type(events, "approval_asked") == []


class MainModelMoves(JobChanges):
    """The tool, on a service whose main model moves off this Mac after one plan."""

    def __init__(self, bench: JobsBench) -> None:
        super().__init__(bench.parts("kept_run"))
        self._bench = bench

    async def plan(
        self, name: str, arguments: JsonObject
    ) -> Plan | ToolResult | Failure:
        planned = await super().plan(name, arguments)
        self._bench.here = set()
        return planned


def test_words_stay_here_when_the_main_model_moves_as_the_job_is_changed(
    tmp_path: Path,
) -> None:
    bench = JobsBench(tmp_path)
    bench.here = {None}
    before = bench.jobs()
    moving = MainModelMoves(bench)
    events = chat_that_changes(bench, {"brief": "Hers is 14."}, KEPT, moving)
    (result,) = of_type(events, "tool_result")
    assert result.payload["text"] == TAKES_A_YES_NOW
    assert bench.jobs() == before


def test_a_coding_session_asks_before_a_job_may_use_more(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    before = bench.jobs()
    in_a_copy = dataclasses.replace(WITH_UNDO, workspace=HANDLE)
    events = chat_that_changes(bench, {"accounts": ["notes"]}, in_a_copy)
    assert len(of_type(events, "approval_asked")) == 1
    assert bench.jobs() == before


@pytest.mark.parametrize(
    ("outside", "fields", "needs"),
    [
        (False, {"model": "opus"}, None),
        (False, {"accounts": ["notes"]}, "standing_change"),
        (True, {"paused": True}, "outside_text"),
        (True, {"every_minutes": 60}, "outside_text"),
    ],
)
def test_a_change_of_what_a_job_may_use_or_one_others_led_to_asks(
    tmp_path: Path, outside: bool, fields: JsonObject, needs: str | None
) -> None:
    bench = JobsBench(tmp_path)
    before = bench.jobs()
    events = asked_in_a_run(bench, outside, **fields)
    (asked,) = of_type(events, "approval_asked")
    assert asked.payload["code_reason"] == needs
    assert bench.jobs() == before


@pytest.mark.parametrize(
    "fields",
    [
        {"paused": True},
        {"every_minutes": 60},
        {"name": "Tides"},
        {"brief": "Say when the tide turns."},
    ],
)
def test_new_words_or_times_go_ahead_with_an_undo(
    tmp_path: Path, fields: JsonObject
) -> None:
    bench = JobsBench(tmp_path)
    before = bench.job("tide-watch")
    events = asked_in_a_run(bench, False, **fields)
    assert of_type(events, "approval_asked") == []
    after = bench.job("tide-watch")
    assert after != before
    (tmp_path / "again").mkdir()
    again = JobChanges(JobsBench(tmp_path / "again").parts())
    plan = planned(again, "tide-watch", **fields)
    assert isinstance(plan, Plan) and plan.undo is not None
    change = own_change_of(plan.undo)
    assert change is not None and change.before == job_fields(before)


def after_a_yes(
    bench: JobsBench, meanwhile: Callable[[], Awaitable[object]], **fields: JsonValue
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
            await run_turn(SESSION, ASKS_FIRST, loop.deps)
            if said != "yes":
                await meanwhile()
        return await loop.events(SESSION)

    events = asyncio.run(body())
    (asked,) = of_type(events, "approval_asked")
    (result,) = of_type(events, "tool_result")
    return str(result.payload["text"]), str(asked.payload["whole"])


def test_a_yes_saves_the_job_the_question_showed(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    # A pause is dated by the yes, so the time that passes doesn't matter.
    passes = timedelta(minutes=5)

    async def later() -> None:
        bench.clock.wall += passes

    told, _ = after_a_yes(bench, later, paused=True)
    assert told.startswith("Changed job morning-mail.")
    assert bench.job("morning-mail").paused_at == utc_text(bench.clock.now())


def test_a_yes_saves_nothing_once_the_job_is_another(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    yours = with_words(bench.job("morning-mail"), "Keep it short.")
    told, whole = after_a_yes(
        bench, lambda: set_jobs(bench.connection, (yours,)), times=["07:00"]
    )
    assert told == SHOWN_HAS_CHANGED and "newsletters" in whole
    assert bench.jobs() == (yours,)


def test_a_yes_saves_no_tool_an_account_got_since_the_question(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    before = bench.jobs()
    more = {"mail": ("mail__draft", "mail__find", "mail__send")}

    async def grown() -> None:
        bench.accounts.update(more)

    told, whole = after_a_yes(bench, grown, paused=True, accounts=["mail"])
    assert told == SHOWN_HAS_CHANGED and "mail__send" not in whole
    assert bench.jobs() == before


def test_an_account_that_grew_since_the_plan_changes_nothing(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    before = bench.jobs()
    tool = JobChanges(bench.parts())
    plan = planned(tool, "tide-watch", accounts=["notes"])
    assert isinstance(plan, Plan)
    bench.accounts["notes"] = ("notes__find", "notes__write")
    arguments: JsonObject = {**MARKS, "job": "tide-watch", "accounts": ["notes"]}
    found = asyncio.run(tool.apply(CHANGE_JOB, arguments, plan))
    assert isinstance(found, ToolResult) and found.text == MOVED
    assert bench.jobs() == before


def test_a_change_refused_by_its_plan_asks_nothing(tmp_path: Path) -> None:
    events = asked_in_a_run(JobsBench(tmp_path), False, every_minutes=30)
    assert of_type(events, "approval_asked") == []
    (result,) = of_type(events, "tool_result")
    assert NOTHING_NEW in str(result.payload["text"])


def test_a_job_is_given_an_account_by_where_it_runs_and_not_the_chat(
    tmp_path: Path,
) -> None:
    bench = JobsBench(tmp_path)
    bench.kept_accounts["diary"] = ("diary__find",)
    tool = JobChanges(bench.parts("kept_run"))
    refusal = planned(tool, "morning-mail", accounts=["diary"])
    assert isinstance(refusal, str) and refusal.startswith("No account named diary")
    changed(tool, "old-letters", accounts=["diary"])
    assert bench.job("old-letters").connector_tools == ("diary__find",)


def test_a_new_name_leaves_the_id_and_the_words(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    before = bench.job("tide-watch")
    changed(JobChanges(bench.parts()), "tide-watch", name="The tide at noon")
    after = bench.job("tide-watch")
    assert after == dataclasses.replace(before, name="The tide at noon")


def test_a_name_written_after_outside_text_marks_the_job(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    tool = JobChanges(bench.parts())
    changed(tool, "tide-watch", name="The tide at noon", outside=True)
    assert bench.job("tide-watch").outside


def test_the_new_brief_keeps_the_message_it_came_from(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    changed(JobChanges(bench.parts()), "tide-watch", brief="Say when.", message=3)
    assert bench.job("tide-watch").told == (ToldLine("Say when.", "chat-1", 3),)


def test_the_question_draws_a_pause_as_one(tmp_path: Path) -> None:
    plan = planned(JobChanges(JobsBench(tmp_path).parts()), "tide-watch", paused=True)
    assert isinstance(plan, Plan) and plan.whole is not None
    asked = "2026-11-26T07:36:00.000Z"
    drawn = proposed_job(dict(plan.whole), ("a1", "h1", "press"), "chat-1", asked)
    assert drawn is not None and drawn.before is not None
    assert (drawn.before.enabled, drawn.job.enabled) == (True, False)


def with_mail(tmp_path: Path) -> tuple[JobsBench, JobChanges]:
    """Give the made-up jobs with a connected account of Gmail, and the tool."""
    bench = JobsBench(tmp_path)
    bench.accounts = {"gmail": ("gmail__get_message",), **bench.accounts}
    return bench, JobChanges(bench.parts())


def test_new_email_is_added_to_the_times_and_each_kind_changes_apart(
    tmp_path: Path,
) -> None:
    bench, tool = with_mail(tmp_path)
    anyone: JsonObject = {"account": "gmail", "senders": []}
    changed(tool, "tide-watch", accounts=["gmail"], on_email=[anyone])
    assert bench.job("tide-watch").starts == (Every(30), OnEmail("gmail"))
    changed(tool, "tide-watch", every_minutes=60)
    assert bench.job("tide-watch").starts == (Every(60), OnEmail("gmail"))
    jo: JsonObject = {"account": "gmail", "senders": ["jo@larkspur.example"]}
    changed(tool, "tide-watch", on_email=[jo])
    only_jo = OnEmail("gmail", ("jo@larkspur.example",))
    assert bench.job("tide-watch").starts == (Every(60), only_jo)
    # No times leaves the email, and no email leaves nothing to start it.
    changed(tool, "tide-watch", times=[])
    assert bench.job("tide-watch").starts == (only_jo,)
    assert "starts must" in str(planned(tool, "tide-watch", on_email=[]))
    changed(tool, "tide-watch", every_minutes=30, on_email=[])
    assert bench.job("tide-watch").starts == (Every(30),)


def test_the_question_says_what_starts_the_job_before_and_after(
    tmp_path: Path,
) -> None:
    bench, tool = with_mail(tmp_path)

    def said(**fields: JsonValue) -> str | None:
        plan = planned(tool, "tide-watch", **fields)
        assert isinstance(plan, Plan), plan
        return plan.said

    anyone: JsonObject = {"account": "gmail", "senders": []}
    assert said(accounts=["gmail"], on_email=[anyone]) == (
        "It runs every 30 minutes now, and every 30 minutes, and when new email from"
        " anyone comes into gmail after your yes."
    )
    assert said(name="Tides") is None
    # With two accounts of Gmail it says which one, by the name you gave it.
    bench.accounts = {
        "Gmail: Personal": ("gmail__get_message",),
        "Gmail: Work": ("gmail2__get_message",),
    }
    work: JsonObject = {"account": "Gmail: Work", "senders": []}
    asked = said(accounts=["Gmail: Work"], on_email=[work])
    assert asked is not None and "anyone comes into Gmail: Work after" in asked


def test_senders_are_words_of_the_chat_that_gives_them(tmp_path: Path) -> None:
    bench, tool = with_mail(tmp_path)
    anyone: JsonObject = {"account": "gmail", "senders": []}
    jo: JsonObject = {"account": "gmail", "senders": ["jo@larkspur.example"]}
    changed(tool, "tide-watch", accounts=["gmail"], on_email=[anyone], outside=True)
    assert not bench.job("tide-watch").outside
    # A chat kept here that names one asks before the job takes it elsewhere.
    plan = planned(tool, "tide-watch", on_email=[jo], kept_here=True)
    assert isinstance(plan, Plan) and plan.whole is not None
    assert plan.whole["sends_out"] is True
    changed(tool, "tide-watch", on_email=[jo], outside=True)
    assert bench.job("tide-watch").outside
    # Taking senders away writes none, so nothing goes out.
    plan = planned(tool, "tide-watch", on_email=[anyone], kept_here=True)
    assert isinstance(plan, Plan) and plan.whole is not None
    assert plan.whole["sends_out"] is False
    changed(tool, "tide-watch", on_email=[anyone], kept_here=True)
    assert bench.job("tide-watch").starts[1] == OnEmail("gmail")


def test_a_job_keeps_no_start_on_an_account_it_may_not_use(tmp_path: Path) -> None:
    bench, tool = with_mail(tmp_path)
    anyone: JsonObject = {"account": "gmail", "senders": []}
    own = "must use that email's account"
    assert own in str(planned(tool, "tide-watch", on_email=[anyone]))
    changed(tool, "tide-watch", accounts=["gmail"], on_email=[anyone])
    assert own in str(planned(tool, "tide-watch", accounts=[]))
    gone: JsonObject = {"account": "gmail2", "senders": []}
    found = str(planned(tool, "tide-watch", on_email=[gone]))
    assert found.startswith("New email in gmail2 can't start a job.")
    assert "Gmail accounts: gmail." in found
    assert bench.job("tide-watch").starts == (Every(30), OnEmail("gmail"))


def test_more_times_go_beside_the_one_the_job_has(tmp_path: Path) -> None:
    bench, tool = with_mail(tmp_path)
    friday: JsonObject = {"times": ["18:00"], "days": ["fri"]}
    changed(tool, "morning-mail", more_times=[friday])
    first, second = bench.job("morning-mail").starts
    assert first == AtTimes(("08:30",), ("mon", "fri"))
    assert second == AtTimes(("18:00",), ("fri",))
    # Which of the two is meant is not said, so nothing is guessed.
    assert planned(tool, "morning-mail", days=["sat"]) == SEVERAL_TIMES
    assert planned(tool, "morning-mail", times=["09:00"]) == DAYS_UNSAID
    changed(tool, "morning-mail", times=["09:00"], days=["sat"], more_times=[friday])
    assert bench.job("morning-mail").starts == (
        AtTimes(("09:00",), ("sat",)),
        AtTimes(("18:00",), ("fri",)),
    )


def test_a_job_is_given_the_model_you_name_and_goes_back_to_the_main_one(
    tmp_path: Path,
) -> None:
    bench = JobsBench(tmp_path)
    tool, before = JobChanges(bench.parts()), bench.job("tide-watch")
    told = changed(tool, "tide-watch", model="Opus")
    assert bench.job("tide-watch") == dataclasses.replace(before, model="frontier")
    assert NEXT_RUN_ON.format(model="Claude Opus 5.6") in told
    told = changed(tool, "tide-watch", model="")
    assert bench.job("tide-watch") == before
    assert NEXT_RUN_ON.format(model="the main model") in told


def test_a_model_that_is_not_one_is_refused_with_those_there_are(
    tmp_path: Path,
) -> None:
    tool = JobChanges(JobsBench(tmp_path).parts())
    names = "Claude Opus 5.6, Claude Haiku 5.5, Qwen4 35B"
    for words in ("Claude", "Made-up 9"):
        said = planned(tool, "tide-watch", model=words)
        assert said == NOT_ONE_MODEL.format(words=words, models=names)


def test_a_failure_to_read_the_models_is_given_as_it_is(tmp_path: Path) -> None:
    down = Failure("unavailable", "none", "The made-up store is down.", "made up")

    async def models() -> Failure:
        return down

    parts = dataclasses.replace(JobsBench(tmp_path).parts(), models=models)
    arguments = {**MARKS, "job": "tide-watch", "model": "Opus"}
    assert asyncio.run(JobChanges(parts).plan(CHANGE_JOB, arguments)) == down


def test_another_model_alone_is_left_to_a_press_unless_words_go_out(
    tmp_path: Path,
) -> None:
    bench = JobsBench(tmp_path)
    tool = JobChanges(bench.parts("kept_run"))
    alone = planned(tool, "tide-watch", model="Opus")
    more = planned(tool, "tide-watch", model="Opus", every_minutes=60)
    kept = planned(tool, "old-letters", model="Opus")
    assert isinstance(alone, Plan) and isinstance(more, Plan)
    assert isinstance(kept, Plan) and kept.whole is not None
    assert (alone.press_is_enough, more.press_is_enough) == (True, False)
    # What the job read here goes to that model, and the question says so.
    assert (kept.press_is_enough, kept.whole["sends_out"]) == (False, True)
    changed(tool, "old-letters", model="Opus")
    letters = bench.job("old-letters")
    assert (letters.kept_here, letters.model) == (False, "frontier")
    assert letters.sent_out_at is not None


def test_a_kept_job_stays_kept_on_a_model_here_or_the_main_one(tmp_path: Path) -> None:
    bench = JobsBench(tmp_path)
    bench.here = {"local"}
    tool = JobChanges(bench.parts("kept_run"))
    changed(tool, "old-letters", model="Qwen4")
    assert bench.job("old-letters").kept_here
    told = changed(tool, "old-letters", model="")
    assert bench.job("old-letters").kept_here
    # The main model is elsewhere, so it isn't the one that answers.
    assert "Its next run uses a model on this Mac." in told

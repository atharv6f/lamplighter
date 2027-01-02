"""The marks a job or a skill takes from its session, which no model is asked for."""

import asyncio
import dataclasses
from pathlib import Path

import pytest

from lamplighter.adapters import JobProposals
from lamplighter.adapters.job_proposal import PROPOSE_JOB
from lamplighter.app.joined_tools import JoinedTools
from lamplighter.app.skill_header import SkillFile, read_skill_file
from lamplighter.app.skill_making import PROPOSE_SKILL
from lamplighter.core import NamedModel, TurnEnd, Waiting, run_turn
from lamplighter.core.arguments_check import problems
from lamplighter.ports import (
    Event,
    Failure,
    JobStore,
    JsonObject,
    ToolCallPart,
    ToolProvider,
    utc_text,
)
from tests.any_page import any_page
from tests.any_skill import any_skill
from tests.ladder_kit import LOCAL_PROFILE
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.no_places import no_places
from tests.question_kit import DONE, asks, of_type, results, typed
from tests.run_history import PRICES, SESSION, SPEC, inbound, open_run
from tests.saved_jobs_kit import store_of
from tests.skill_kit import ASKS_FIRST, SkillKit
from tests.stub_tools import StubTools
from tests.waiting_clock import JumpingPastThreadsClock

JOB: JsonObject = {
    "id": "evening-walk",
    "times": ["18:00"],
    "days": ["sun"],
    "brief": "Remind me to walk.",
    "accounts": [],
}
SKILL: JsonObject = {
    "name": "whole-log",
    "description": "Read a made-up log whole before writing about it.",
    "body": "When a made-up log is named, read all of it first.\n",
}
# A kept session is read only by a model on this Mac.
ON_THIS_MAC = dataclasses.replace(
    SPEC, models=(NamedModel(SPEC.models[0].name, LOCAL_PROFILE, PRICES),)
)
EVERY_SESSION = [(False, False), (False, True), (True, False), (True, True)]


def job_tool(store: Path, saved: JobStore) -> JobProposals:
    return JobProposals(
        store,
        saved,
        lambda: "UTC",
        lambda: True,
        lambda kept_here: {},
        any_skill,
        any_page,
        no_places,
        JumpingPastThreadsClock(),
    )


def run_to_a_yes(
    tool: ToolProvider, call: ToolCallPart, kept_here: bool, outside: bool
) -> tuple[Event, ...]:
    """Propose in a session of these marks, say yes, and give the events."""
    clock = JumpingPastThreadsClock()
    played = in_order(asks(call), DONE, DONE)
    tools = JoinedTools(StubTools(clock), tool)
    loop = in_memory(ModelByRequest(played), clock, tools)
    # A new skill you asked for makes no question of its own.
    rules = ASKS_FIRST.rules
    spec = dataclasses.replace(ON_THIS_MAC, kept_here=kept_here, rules=rules)
    first = dataclasses.replace(inbound("m1", "Set that up."), outside=outside)

    async def body() -> tuple[Event, ...]:
        accepted = await loop.inbox.accept(first)
        assert not isinstance(accepted, Failure), accepted
        assert isinstance(await run_turn(SESSION, spec, loop.deps), Waiting)
        yes = typed("m2", "yes", utc_text(clock.now()))
        accepted = await loop.inbox.accept(yes)
        assert not isinstance(accepted, Failure), accepted
        assert isinstance(await run_turn(SESSION, spec, loop.deps), TurnEnd)
        return await loop.events(SESSION)

    return asyncio.run(body())


def check_question(
    events: tuple[Event, ...],
    kept_here: bool,
    outside: bool,
    clean_rule: str = "standing_change",
) -> None:
    (asked,) = of_type(events, "approval_asked")
    rule = "tainted_standing" if outside else clean_rule
    assert asked.payload["rule_id"] == rule
    # You are shown the marks, though the model never gave them.
    summary = str(asked.payload["summary"])
    assert f"private: {str(kept_here).lower()}" in summary
    assert f"outside: {str(outside).lower()}" in summary


@pytest.mark.parametrize(("private", "outside"), EVERY_SESSION)
def test_a_job_takes_its_session_s_marks(
    tmp_path: Path, kept_here: bool, outside: bool
) -> None:
    call = ToolCallPart(id="j1", name=PROPOSE_JOB, arguments=JOB)
    saved = store_of()
    events = run_to_a_yes(job_tool(tmp_path, saved), call, kept_here, outside)
    check_question(events, kept_here, outside)
    held = asyncio.run(saved.all())
    assert not isinstance(held, Failure), held
    (job,) = [each.job for each in held]
    assert (job.kept_here, job.outside) == (kept_here, outside)
    # It keeps the message you asked in, by its place in the chat. Text that
    # came from outside is no message of yours.
    (line,) = job.told
    asked_in = of_type(events, "user_message")[0].seq
    from_you = (None, None) if outside else (SESSION, asked_in)
    assert (line.chat, line.message) == from_you
    assert not results(events)[-1]["is_error"]


@pytest.mark.parametrize("kept_here", [True, False])
def test_a_job_takes_the_mark_of_the_run_that_proposes_it(
    tmp_path: Path, kept_here: bool
) -> None:
    # A chat is made kept here by its switch, with settings that are not.
    call = ToolCallPart(id="j1", name=PROPOSE_JOB, arguments=JOB)
    clock = JumpingPastThreadsClock()
    tools = JoinedTools(StubTools(clock), job_tool(tmp_path, store_of()))
    loop = in_memory(ModelByRequest(in_order(DONE)), clock, tools)

    async def body() -> tuple[Event, ...]:
        await loop.log.append(SESSION, open_run(call, kept_here=kept_here), 0)
        assert isinstance(await run_turn(SESSION, ON_THIS_MAC, loop.deps), Waiting)
        return await loop.events(SESSION)

    check_question(asyncio.run(body()), kept_here, False)


@pytest.mark.parametrize("outside", [False, True])
def test_a_skill_takes_its_session_s_outside_mark(
    tmp_path: Path, outside: bool
) -> None:
    kit = SkillKit(tmp_path)
    call = ToolCallPart(id="k1", name=PROPOSE_SKILL, arguments=SKILL)
    events = run_to_a_yes(kit.tool, call, False, outside)
    check_question(events, False, outside, ASKS_FIRST.rules[-1].id)
    made = read_skill_file(kit.in_use(str(SKILL["name"])))
    assert isinstance(made, SkillFile) and made.outside is outside


def test_a_model_may_give_neither_mark(tmp_path: Path) -> None:
    (job,) = job_tool(tmp_path, store_of()).list_tools()
    _, skill = SkillKit(tmp_path).tool.list_tools()
    for entry, given in ((job, JOB), (skill, SKILL)):
        assert problems(entry.spec.arguments_schema, given) == ()
        for mark in ("private", "outside"):
            assert problems(entry.spec.arguments_schema, {**given, mark: False})

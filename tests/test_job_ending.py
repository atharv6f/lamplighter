"""A job's own run says how the job went, and is asked once when it doesn't."""

import asyncio
import json
from collections.abc import Sequence
from dataclasses import replace

import pytest

from lamplighter.adapters import ScriptedReply, ScriptedTool, ScriptedTools
from lamplighter.core import RunSpec, job_run_spec, run_turn
from lamplighter.core.connect_app import CONNECT_APP
from lamplighter.core.harness_texts import (
    CLAIMED_AND_NOT_DONE,
    JOB_END_UNSAID,
    sent_back,
)
from lamplighter.core.job_ending import (
    END_JOB,
    MOST_LINE_CHARS,
    NOTED,
    JobEnding,
    WithJobEnd,
    is_yours_to_do,
    job_ending,
    with_end_job,
)
from lamplighter.core.run_view import CallRecord
from lamplighter.ports import (
    Event,
    Failure,
    Inbound,
    JsonObject,
    TextPart,
    ToolCallPart,
    ToolResult,
    ToolSpec,
)
from tests.fake_clock import FakeClock
from tests.loop_kit import Loop, in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, SPEC
from tests.stub_tools import StubTools
from tests.test_job_check_step import job_brief

JOB = job_run_spec(SPEC)
# What a run says of what is left to you when nothing is.
NEWS: JsonObject = {"user_must": "", "otherwise": ""}
REPLY = "I couldn't open your mail: no Gmail account is connected."


def says(text: str) -> ScriptedReply:
    return ScriptedReply((TextPart(text),), "end")


def ends(
    ending: str = "could_not_finish", headline: str = "No Gmail account"
) -> ScriptedReply:
    arguments: JsonObject = {"ending": ending, "headline": headline, **NEWS}
    return ScriptedReply((ToolCallPart("c1", END_JOB, arguments),), "tool_calls")


async def run_of(loop: Loop, spec: RunSpec, first: Inbound) -> tuple[Event, ...]:
    accepted = await loop.inbox.accept(first)
    assert not isinstance(accepted, Failure), accepted
    await run_turn(SESSION, spec, loop.deps)
    return await loop.events(SESSION)


def ran(*replies: ScriptedReply, spec: RunSpec = JOB) -> tuple[Event, ...]:
    loop = in_memory(ModelByRequest(in_order(*replies)))
    return asyncio.run(run_of(loop, spec, job_brief()))


def payloads(events: Sequence[Event], kind: str) -> list[JsonObject]:
    return [event.payload for event in events if event.type == kind]


def said(events: Sequence[Event]) -> object:
    (end,) = payloads(events, "run_end")
    return end["job_ending"]


# What a run said is kept with its end.


def test_what_the_run_said_is_saved_with_its_end() -> None:
    events = ran(ends(), says(REPLY))
    assert said(events) == {
        "ending": "could_not_finish",
        "headline": "No Gmail account",
        "user_must": "",
        "otherwise": "",
    }
    assert [each["text"] for each in payloads(events, "tool_result")] == [NOTED]
    assert payloads(events, "reply_sent_back") == []


def test_the_last_word_counts() -> None:
    events = ran(ends("done", "Mail sorted"), ends(), says(REPLY))
    assert said(events) == {
        "ending": "could_not_finish",
        "headline": "No Gmail account",
        "user_must": "",
        "otherwise": "",
    }


def test_a_call_that_leaves_out_what_is_left_to_you_is_asked_for_it() -> None:
    short: JsonObject = {"ending": "done", "headline": "School wrote"}
    call = ScriptedReply((ToolCallPart("c1", END_JOB, short),), "tool_calls")
    events = ran(call, ends("done", "School wrote"), says(REPLY))
    results = payloads(events, "tool_result")
    assert [each["is_error"] for each in results] == [True, False]
    assert "user_must" in str(results[0]["text"])


def test_a_call_with_an_ending_there_is_none_of_says_nothing() -> None:
    events = ran(ends("maybe"), says(REPLY), says(REPLY))
    assert [each["is_error"] for each in payloads(events, "tool_result")] == [True]
    assert said(events) is None


def test_a_rehearsal_says_it_too() -> None:
    events = ran(ends(), says(REPLY), spec=replace(JOB, kind="shadow"))
    assert said(events) is not None


def test_a_run_cut_off_by_a_limit_keeps_what_it_said() -> None:
    events = ran(ends(), says(REPLY), spec=replace(JOB, max_steps=1))
    (end,) = payloads(events, "run_end")
    assert end["reason"] == "limit"
    assert end["job_ending"] is not None


# A run that never said is asked, once.


def test_a_run_that_never_said_is_asked_for_it() -> None:
    events = ran(says(REPLY), ends(), says(REPLY))
    (note,) = payloads(events, "reply_sent_back")
    assert note["note"] == sent_back((JOB_END_UNSAID,))
    assert said(events) is not None
    assert len(payloads(events, "reply_ready")) == 1


def test_a_run_is_asked_once_and_its_next_reply_is_sent_all_the_same() -> None:
    events = ran(says(REPLY), says(REPLY))
    assert len(payloads(events, "reply_sent_back")) == 1
    assert len(payloads(events, "reply_ready")) == 1
    assert said(events) is None


def test_a_run_near_its_limit_sends_the_reply_it_has() -> None:
    # Two calls are left: enough to say it and write the reply again only if
    # nothing goes wrong.
    events = ran(says(REPLY), spec=replace(JOB, max_steps=3))
    assert payloads(events, "reply_sent_back") == []
    (reply,) = payloads(events, "reply_ready")
    assert str(reply["text"]).startswith(REPLY)


def test_a_claim_that_is_not_so_goes_back_in_the_same_note() -> None:
    claim = "I've saved the plan to plan.md."
    events = ran(says(claim), ends(), says(REPLY))
    (note,) = payloads(events, "reply_sent_back")
    assert note["note"] == sent_back((CLAIMED_AND_NOT_DONE, JOB_END_UNSAID))


# The tool is a job's alone.


def test_only_a_job_s_run_is_given_its_two_tools() -> None:
    def names(spec: RunSpec) -> list[str]:
        model = ModelByRequest(in_order(says("Hello."), says("Hello.")))
        asyncio.run(run_of(in_memory(model), spec, job_brief()))
        return [tool.name for tool in model.requests[0].tools]

    assert set(names(JOB)) - set(names(SPEC)) == {END_JOB, CONNECT_APP}
    assert names(JOB) == sorted(names(JOB))


def test_a_job_s_run_has_a_config_id_of_its_own() -> None:
    assert JOB.config_id != SPEC.config_id
    assert JOB.portable_config_id == SPEC.portable_config_id


def test_a_tool_of_the_same_name_is_refused() -> None:
    async def nothing(arguments: JsonObject) -> ToolResult:
        del arguments
        return ToolResult("", False, "none")

    other = ToolSpec(END_JOB, "Another tool.", {"type": "object", "properties": {}})
    with pytest.raises(ValueError, match="rename it"):
        with_end_job(ScriptedTools([ScriptedTool(other, nothing)]).list_tools())


def test_every_other_call_is_left_to_the_provider() -> None:
    inner = StubTools(FakeClock())
    joined = WithJobEnd(inner)
    names = {entry.spec.name for entry in joined.list_tools()}
    assert names == {entry.spec.name for entry in inner.list_tools()} | {END_JOB}
    assert joined.target(END_JOB, {}) == "job"


# Reading the headline.


def test_a_headline_is_kept_to_one_short_line() -> None:
    arguments = {"ending": "done", "headline": " Two\n lines " + "x" * 200, **NEWS}
    call = CallRecord((END_JOB, "json", json.dumps(arguments)), 4, NOTED)
    found = job_ending([call])
    assert isinstance(found, JobEnding)
    assert found.headline.startswith("Two lines x")
    assert len(found.headline) == MOST_LINE_CHARS


def test_a_call_with_no_answer_yet_said_nothing() -> None:
    arguments = '{"ending":"done","headline":"Mail sorted"}'
    assert job_ending([CallRecord((END_JOB, "json", arguments), 4, None)]) is None


# Reading what the run left to you.


def said_by(**more: str) -> JobEnding:
    arguments = {"ending": "done", "headline": "School wrote", **NEWS, **more}
    found = job_ending([CallRecord((END_JOB, "json", json.dumps(arguments)), 4, NOTED)])
    assert found is not None
    return found


def test_a_run_leaves_you_something_only_with_what_goes_wrong_without_you() -> None:
    whole = said_by(user_must=" Sign the\n form ", otherwise="Leo can't go")
    assert (whole.user_must, whole.otherwise) == ("Sign the form", "Leo can't go")
    assert is_yours_to_do(whole)
    assert not is_yours_to_do(said_by(user_must="Read it", otherwise=" "))
    assert not is_yours_to_do(said_by(user_must="", otherwise="Leo can't go"))
    assert not is_yours_to_do(said_by())

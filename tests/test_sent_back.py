"""A whole reply goes back to the model, once, when the run's record says otherwise."""

import asyncio
from collections.abc import Sequence
from dataclasses import replace

import pytest

from lamplighter.adapters import ScriptedReply, ScriptedTool, ScriptedTools
from lamplighter.adapters.job_proposal import PROPOSE_JOB
from lamplighter.app.job_changing import CHANGE_JOB
from lamplighter.core import RunSpec, harness_texts, run_turn
from lamplighter.core.connector_grant import GrantedSet, open_name
from lamplighter.core.harness_texts import CLAIMED_AND_NOT_DONE, sent_back
from lamplighter.core.reply_footer import NOTHING_CHANGED
from lamplighter.core.transcript import rebuild_messages
from lamplighter.ports import (
    Event,
    Failure,
    JsonObject,
    Message,
    TextPart,
    ToolCallPart,
    ToolResult,
    ToolSpec,
)
from tests.loop_kit import Loop, in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import Scene, asks, put, scene_of
from tests.run_history import SESSION, SPEC, inbound

SCHEMA: JsonObject = {"type": "object", "properties": {}}
NOTES = GrantedSet("notes.read", "Read made-up notes.", ("notes__find",))
MAIL = GrantedSet("mail.read", "Read made-up mail.", ("mail__search",))
GRANTED = replace(SPEC, connector_sets=(MAIL, NOTES))
CLAIM = "I've saved the plan to plan.md."
NOT_FOUND = "You have no note about tea."
CLAIMED = sent_back((CLAIMED_AND_NOT_DONE,))


def not_used(*servers: str) -> str:
    names = [open_name(server) for server in servers]
    return sent_back((harness_texts.opened_and_not_used(names),))


def says(text: str) -> ScriptedReply:
    return ScriptedReply((TextPart(text),), "end")


def opens(server: str, call_id: str = "c1") -> ScriptedReply:
    return ScriptedReply((ToolCallPart(call_id, open_name(server), {}),), "tool_calls")


def finds(call_id: str = "c2") -> ScriptedReply:
    return ScriptedReply((ToolCallPart(call_id, "notes__find", {}),), "tool_calls")


def accounts(
    is_error: bool = False, description: str = "Find a note."
) -> ScriptedTools:
    """Give one tool for each made-up account, which answer or fail."""

    async def answered(arguments: JsonObject) -> ToolResult:
        del arguments
        return ToolResult("A made-up answer.", is_error, "none")

    return ScriptedTools(
        [
            ScriptedTool(ToolSpec("notes__find", description, SCHEMA), answered),
            ScriptedTool(ToolSpec("mail__search", "Search mail.", SCHEMA), answered),
        ]
    )


def loop_of(*replies: ScriptedReply, tools: ScriptedTools | None = None) -> Loop:
    return in_memory(ModelByRequest(in_order(*replies)), tools=tools or accounts())


async def one_run(
    loop: Loop, spec: RunSpec = GRANTED, native_id: str = "n1"
) -> tuple[Event, ...]:
    accepted = await loop.inbox.accept(inbound(native_id, "Do I have a note on tea?"))
    assert not isinstance(accepted, Failure), accepted
    await run_turn(SESSION, spec, loop.deps)
    return await loop.events(SESSION)


def ran(
    *replies: ScriptedReply, spec: RunSpec = GRANTED, tools: ScriptedTools | None = None
) -> tuple[Event, ...]:
    return asyncio.run(one_run(loop_of(*replies, tools=tools), spec))


def notes_of(events: Sequence[Event]) -> list[object]:
    return [e.payload["note"] for e in events if e.type == "reply_sent_back"]


def told(events: Sequence[Event]) -> list[object]:
    return [e.payload["text"] for e in events if e.type == "reply_ready"]


# An account opened and left at that.


def test_a_reply_from_an_account_nobody_looked_in_goes_back_and_is_not_sent() -> None:
    events = ran(opens("notes"), says(NOT_FOUND), finds(), says("You have one."))
    assert notes_of(events) == [not_used("notes")]
    assert told(events) == ["You have one."]


def test_a_reply_after_a_look_in_the_account_is_sent() -> None:
    assert notes_of(ran(opens("notes"), finds(), says(NOT_FOUND))) == []


def test_a_look_that_failed_is_a_look() -> None:
    failing = accounts(is_error=True)
    events = ran(opens("notes"), finds(), says("I couldn't look."), tools=failing)
    assert notes_of(events) == []


BOTH = ScriptedReply(
    (
        ToolCallPart("c1", open_name("mail"), {}),
        ToolCallPart("c3", open_name("notes"), {}),
        ToolCallPart("c4", open_name("mail"), {}),
    ),
    "tool_calls",
)


def test_an_answer_found_in_one_account_is_sent_though_another_was_opened() -> None:
    assert notes_of(ran(BOTH, finds(), says("You have one."))) == []


@pytest.mark.parametrize("tool", [PROPOSE_JOB, CHANGE_JOB])
def test_an_account_opened_for_a_job_to_use_sends_nothing_back(tool: str) -> None:
    # Qwen4, told it hadn't looked there, once proposed the same job again.
    async def saved(arguments: JsonObject) -> ToolResult:
        del arguments
        return ToolResult("Saved job evening-notes.", False, "none")

    tools = ScriptedTools(
        [ScriptedTool(ToolSpec(tool, "Set up a job.", SCHEMA), saved)]
    )
    writes = ScriptedReply((ToolCallPart("c2", tool, {}),), "tool_calls")
    events = ran(opens("notes"), writes, says("Your job is set."), tools=tools)
    assert notes_of(events) == []
    assert told(events) == ["Your job is set."]


def test_every_account_opened_is_named_once_when_none_was_looked_in() -> None:
    events = ran(BOTH, says(NOT_FOUND), says(NOT_FOUND))
    assert notes_of(events) == [not_used("mail", "notes")]


def test_an_account_that_did_not_open_sends_nothing_back() -> None:
    # Its tools' texts are over half of what the made-up model can hold.
    events = ran(
        opens("notes"),
        says("I can't open your notes."),
        tools=accounts(description="x" * 120_000),
    )
    assert [e.payload["is_error"] for e in events if e.type == "tool_result"] == [True]
    assert notes_of(events) == []


def test_an_account_opened_in_an_earlier_run_is_not_asked_about_again() -> None:
    async def scenario() -> None:
        loop = loop_of(opens("notes"), finds(), says("One."), says("You're welcome."))
        await one_run(loop)
        events = await one_run(loop, native_id="n2")
        assert notes_of(events) == []
        assert told(events) == ["One.", "You're welcome."]

    asyncio.run(scenario())


# A change claimed and not made.


def acted_in(scene: Scene, spec: RunSpec = SPEC) -> tuple[Event, ...]:
    async def scenario() -> tuple[Event, ...]:
        try:
            await scene.say(inbound("n1", "Save the plan."))
            await scene.turn(spec)
            return await scene.events()
        finally:
            scene.close()

    return asyncio.run(scenario())


def test_a_change_only_claimed_is_made_once_the_reply_went_back() -> None:
    scene = scene_of(says(CLAIM), asks(put("plan", "Tea at four.")), says(CLAIM))
    events = acted_in(scene)
    assert notes_of(events) == [CLAIMED]
    assert scene.world.texts == {"plan": "Tea at four."}
    (reply,) = told(events)
    assert str(reply).startswith(CLAIM)
    assert NOTHING_CHANGED not in str(reply)


def test_a_change_that_was_made_sends_nothing_back() -> None:
    scene = scene_of(asks(put("plan", "Tea at four.")), says(CLAIM))
    assert notes_of(acted_in(scene)) == []


def test_a_rehearsal_s_claim_is_left_alone() -> None:
    # Its change is recorded and not made, as its model is told.
    scene = scene_of(asks(put("plan", "Tea at four.")), says(CLAIM))
    assert notes_of(acted_in(scene, replace(SPEC, kind="shadow"))) == []
    assert scene.world.texts == {}


def test_a_reply_wrong_in_both_ways_is_told_both() -> None:
    events = ran(opens("notes"), says(CLAIM), says("Not done."))
    reasons = (harness_texts.opened_and_not_used(["open_notes"]), CLAIMED_AND_NOT_DONE)
    assert notes_of(events) == [sent_back(reasons)]


# Once, and never where it would cost you the reply.


def test_a_reply_goes_back_once_and_the_next_is_sent_whatever_it_says() -> None:
    events = ran(says(CLAIM), says(CLAIM))
    assert notes_of(events) == [CLAIMED]
    assert told(events) == [f"{CLAIM}\n\n{NOTHING_CHANGED}"]


def test_a_run_at_its_limit_sends_the_reply_it_has() -> None:
    events = ran(says(CLAIM), spec=replace(GRANTED, max_steps=1))
    assert notes_of(events) == []
    assert told(events) == [f"{CLAIM}\n\n{NOTHING_CHANGED}"]


def test_the_note_stays_under_its_reply_in_every_later_request() -> None:
    async def scenario() -> None:
        model = ModelByRequest(
            in_order(opens("notes"), says(NOT_FOUND), finds(), says("One."), says("Hi"))
        )
        loop = in_memory(model, tools=accounts())
        await one_run(loop)
        events = await one_run(loop, native_id="n2")
        pair = (
            Message("assistant", (TextPart(NOT_FOUND),)),
            Message("user", (TextPart(not_used("notes")),)),
        )
        later = model.requests[2:]
        assert [request.messages[3:5] for request in later] == [pair, pair, pair]
        rebuilt = rebuild_messages(events)
        assert not isinstance(rebuilt, Failure)
        assert rebuilt[3:5] == pair

    asyncio.run(scenario())

"""A shadow run: a rehearsal that changes nothing, sends nothing and asks no one."""

import dataclasses

from lamplighter.core import TurnEnd, harness_texts, run_turn
from lamplighter.core.day_tally import CapsReached
from lamplighter.core.policy import SHADOW_RUN, Rule
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.shadow_report import SHADOW_BUDGET
from lamplighter.ports import Event, ToolCallPart
from tests.asking_tools import AskingTools
from tests.question_kit import (
    DONE,
    Scene,
    acted,
    asks,
    of_type,
    put,
    results,
    scene_of,
    send,
    with_rules,
)
from tests.run_history import SESSION, SPEC, inbound

SHADOW = dataclasses.replace(SPEC, kind="shadow")


async def rehearsed(scene: Scene, spec: RunSpec = SHADOW) -> None:
    await scene.say(inbound("m1", "Do the job."))
    ended = await scene.turn(spec)
    assert isinstance(ended, TurnEnd), ended
    assert ended.reason == "done", ended
    # Nothing goes to the outbox: not the reply, and no question.
    assert await scene.loop.due() == ()


def started(events: tuple[Event, ...]) -> Event:
    (run,) = of_type(events, "run_started")
    return run


def note(call_id: str = "n1") -> ToolCallPart:
    return ToolCallPart(id=call_id, name="note", arguments={"n": 1})


def test_a_change_in_a_rehearsal_is_recorded_and_not_done() -> None:
    scene = scene_of(asks(put("notes", "made-up")))
    events = acted(scene, rehearsed)
    (result,) = results(events)
    assert result["harness"] == "shadow_skipped"
    assert result["text"] == harness_texts.SHADOW_SKIPPED
    assert (result["decision"], result["rule_id"]) == ("skipped", SHADOW_RUN)
    assert result["is_error"] is True
    # Nothing was changed, and no effect was begun.
    assert scene.world.texts == {}
    assert scene.rows == {}
    assert of_type(events, "tool_intent") == []
    assert started(events).payload["trigger"] == "shadow"


def test_a_read_off_this_mac_runs_only_in_a_rehearsal_you_asked_for() -> None:
    async def yours(scene: Scene) -> None:
        await rehearsed(scene, dataclasses.replace(SHADOW, reads_off_mac=True))

    scene = scene_of(asks(send("notes: made-up")), asks(put("notes", "made-up")))
    read, change = results(acted(scene, yours))
    assert "harness" not in read
    assert len(scene.sent) == 1
    assert change["harness"] == "shadow_skipped"
    assert scene.world.texts == {}


def test_a_send_in_a_rehearsal_is_recorded_and_not_sent() -> None:
    scene = scene_of(asks(send("notes: made-up")))
    events = acted(scene, rehearsed)
    assert [result["harness"] for result in results(events)] == ["shadow_skipped"]
    assert scene.sent == []


def test_a_read_in_a_rehearsal_runs() -> None:
    scene = scene_of(asks(note()))
    events = acted(scene, rehearsed)
    (result,) = results(events)
    assert "harness" not in result
    assert result["is_error"] is False


def test_a_rehearsal_lists_no_sub_run_and_starts_none() -> None:
    # A child would be a run of its own, whose changes no rehearsal skips.
    explore = ToolCallPart(id="e1", name="explore", arguments={"task": "Look."})
    scene = scene_of(asks(explore))
    offered = dataclasses.replace(SHADOW, sub_runs=("explore",))

    async def body(scene: Scene) -> None:
        await rehearsed(scene, offered)

    events = acted(scene, body)
    (result,) = results(events)
    assert result["harness"] == "unknown_tool"
    assert of_type(events, "tool_intent") == []


def test_a_read_a_rule_asks_about_runs_in_a_rehearsal_as_in_the_job() -> None:
    asking = dataclasses.replace(
        with_rules(Rule("ask_note", "ask", tool="note")), kind="shadow"
    )

    async def body(scene: Scene) -> None:
        await rehearsed(scene, asking)

    events = acted(scene_of(asks(note())), body)
    assert of_type(events, "approval_asked") == []
    assert results(events)[-1]["is_error"] is False


def answered_no() -> tuple[Event, ...]:
    """The log of a rehearsal whose read its server asks about, and others see."""
    # The model is told to call it again, and then the question is put.
    first, again = (
        ToolCallPart(id=call_id, name="look", arguments={"q": "made up"})
        for call_id in ("l1", "l2")
    )
    scene = scene_of(asks(first), asks(again))
    scene.loop.tools = AskingTools(others_see=True)

    async def body(scene: Scene) -> None:
        await rehearsed(scene, dataclasses.replace(SHADOW, reads_off_mac=True))

    return acted(scene, body)


def test_a_question_of_a_server_is_answered_no_at_once_in_a_rehearsal() -> None:
    events = answered_no()
    (request,) = of_type(events, "approval_asked")
    (answered,) = of_type(events, "approval_answered")
    assert answered.payload == {
        "approval_id": request.payload["approval_id"],
        "answer": "no",
        "answered_by": "shadow",
        "channel": None,
        "unexpected": False,
        "proof": None,
    }
    assert answered.seq == request.seq + 1
    assert results(events)[-1]["harness"] == "declined"


def test_a_run_that_is_not_a_rehearsal_puts_its_reply_in_the_outbox() -> None:
    scene = scene_of(DONE)

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Hello."))
        assert isinstance(await scene.turn(SPEC), TurnEnd)
        assert [out.kind for out in await scene.loop.due()] == ["reply"]

    events = acted(scene, body)
    assert started(events).payload["trigger"] == "message"


def test_a_rehearsal_past_half_the_spend_ends_on_the_budget_and_sends_nothing() -> None:
    scene = scene_of(DONE)

    async def half_spent() -> CapsReached:
        return CapsReached(micro_dollars=None, runs=None, half_spent=True)

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Do the job."))
        deps = dataclasses.replace(scene.loop.deps, daily_cap=half_spent)
        ended = await run_turn(SESSION, SHADOW, deps)
        assert isinstance(ended, TurnEnd), ended
        assert await scene.loop.due() == ()

    events = acted(scene, body)
    (end,) = of_type(events, "run_end")
    assert (end.payload["reason"], end.payload["detail"]) == ("limit", SHADOW_BUDGET)
    assert of_type(events, "model_request") == []

"""A tool's server asks you to confirm a call: you are asked, never the model."""

import asyncio
import dataclasses
from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.core import Turned, TurnEnd, Waiting, harness_texts, run_turn
from lamplighter.core.action import action_hash
from lamplighter.core.policy import Rule
from lamplighter.core.question import MOST_SUMMARY_CHARS
from lamplighter.core.run_spec import RunSpec
from lamplighter.core.run_view import view_of
from lamplighter.ports import (
    Event,
    Failure,
    TextPart,
    ToolCallPart,
    Usage,
    question_hash,
    utc_text,
)
from tests.asking_tools import QUESTION, AskingTools
from tests.kill_kit import Killed
from tests.loop_kit import Loop, in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import of_type, typed
from tests.run_history import SESSION, SPEC, inbound
from tests.waiting_clock import JumpingClock

USAGE = Usage(input_uncached=100, cache_read=0, cache_write=0, output=20)
DONE = ScriptedReply((TextPart(text="Done."),), "end", USAGE)
HASH = question_hash(QUESTION)
SERVER_LINES = (
    "made_up_mail asks: Made-up mail asks: may Lamplighter read this?\n"
    'Your yes sends MADE_UP_ONCE (the server calls it "Allow once").'
)


def call(name: str, call_id: str, q: str = "inbox") -> ScriptedReply:
    part = ToolCallPart(id=call_id, name=name, arguments={"q": q})
    return ScriptedReply((part,), "tool_calls", USAGE)


@dataclasses.dataclass
class Scene:
    loop: Loop
    tools: AskingTools
    model: ModelByRequest

    async def turn(self, spec: RunSpec = SPEC) -> Turned:
        return await run_turn(SESSION, spec, self.loop.deps)

    async def say(self, native_id: str, text: str) -> None:
        now = utc_text(self.loop.clock.now())
        accepted = await self.loop.inbox.accept(typed(native_id, text, now))
        assert not isinstance(accepted, Failure), accepted

    async def asked(self, text: str = "Look.") -> None:
        await self.loop.inbox.accept(inbound("m1", text))
        assert isinstance(await self.turn(), Waiting)


def scene_of(*replies: ScriptedReply) -> Scene:
    tools = AskingTools()
    model = ModelByRequest(in_order(*replies, DONE, DONE, DONE))
    return Scene(in_memory(model, JumpingClock(), tools), tools, model)


def acted(scene: Scene, body: Callable[[Scene], Awaitable[None]]) -> tuple[Event, ...]:
    async def run() -> tuple[Event, ...]:
        await body(scene)
        return await scene.loop.events(SESSION)

    return asyncio.run(run())


def results(events: tuple[Event, ...]) -> list[dict[str, Any]]:
    return [dict(event.payload) for event in of_type(events, "tool_result")]


def questions(events: tuple[Event, ...]) -> list[dict[str, Any]]:
    return [dict(event.payload) for event in of_type(events, "approval_asked")]


def asked_then_yes(scene: Scene) -> Callable[[Scene], Awaitable[None]]:
    async def body(scene: Scene) -> None:
        await scene.asked()
        await scene.say("m2", "yes")
        assert isinstance(await scene.turn(), TurnEnd)

    return body


def test_a_read_its_server_asks_about_is_put_to_you_and_runs_after_your_yes() -> None:
    scene = scene_of(call("look", "c1"), call("look", "c2"))
    events = acted(scene, asked_then_yes(scene))
    first, second = results(events)
    assert first["harness"] == "server_asks"
    assert first["text"] == harness_texts.server_asks("look", "made_up_mail")
    assert first["server_question"] == {
        "server": "made_up_mail",
        "text": QUESTION.text,
        "yes": "MADE_UP_ONCE",
        "label": "Allow once",
        "hash": HASH,
        "action_hash": action_hash("look", {"q": "inbox"}, "look/inbox"),
    }
    assert second["text"] == '{"from": "look", "outside_text": "Looked."}'
    (asked,) = questions(events)
    assert (asked["rule_id"], asked["question_hash"]) == ("server_asks", HASH)
    assert asked["summary"] == (
        "look asks for your yes: a read that sends something off this Mac. Your"
        " rules allow it (allow_read), and its server asks you too.\n"
        f"  q: inbox\n{SERVER_LINES}"
    )
    (intent,) = [e for e in of_type(events, "tool_intent") if "confirmed" in e.payload]
    assert intent.payload["call_id"] == "c2"
    assert scene.tools.given == [None, HASH]
    assert scene.tools.ran == ["look"]
    # The model is never shown the server's words: they were put to you.
    assert QUESTION.text not in repr(scene.model.requests)
    assert QUESTION.label not in repr(scene.model.requests)
    view = view_of(events)
    assert not isinstance(view, Failure) and view.server_questions == {}


def test_a_change_its_server_asks_about_runs_nothing_until_your_yes() -> None:
    scene = scene_of(call("put", "c1"), call("put", "c2"))
    events = acted(scene, asked_then_yes(scene))

    async def rows() -> list[str]:
        found = await scene.loop.ledger.effects_of(SESSION)
        assert not isinstance(found, Failure)
        return [row.state for row in found]

    # The first row ran nothing, so it failed; the second did the change.
    assert asyncio.run(rows()) == ["failed", "done"]
    first, second = results(events)
    assert first["harness"] == "server_asks"
    assert second["text"] == '{"from": "put", "outside_text": "Put."}'
    assert scene.tools.given == [None, HASH] and scene.tools.ran == ["put"]


def test_a_change_its_server_asks_about_joins_no_card() -> None:
    # Its server's words must be on the card, and a shared one has no room for them.
    parts = [
        ToolCallPart(id="c2", name="put", arguments={"q": "another"}),
        ToolCallPart(id="c3", name="put", arguments={"q": "inbox"}),
    ]
    both = ScriptedReply(tuple(parts), "tool_calls", USAGE)
    scene = scene_of(call("put", "c1"), both)
    asks_first = dataclasses.replace(
        SPEC, rules=(Rule(id="ask_put", decision="ask", tool="put"),)
    )

    async def body(scene: Scene) -> None:
        await scene.loop.inbox.accept(inbound("m1", "Put."))
        assert isinstance(await scene.turn(asks_first), Waiting)
        await scene.say("m2", "yes")
        # The server asked about the first, and the model tries it again with another.
        assert isinstance(await scene.turn(asks_first), Waiting)

    first, second = questions(acted(scene, body))
    assert "also" not in first and "also" not in second


def test_a_question_asked_in_an_earlier_run_is_put_to_you_in_a_later_one() -> None:
    scene = scene_of(call("look", "c1"), DONE, call("look", "c2"))

    async def body(scene: Scene) -> None:
        await scene.loop.inbox.accept(inbound("m1", "Look."))
        assert isinstance(await scene.turn(), TurnEnd)
        await scene.loop.inbox.accept(inbound("m2", "Look again."))
        assert isinstance(await scene.turn(), Waiting)

    events = acted(scene, body)
    (asked,) = questions(events)
    assert asked["rule_id"] == "server_asks"
    assert scene.tools.given == [None]


def test_a_refusal_stands_over_a_server_s_question() -> None:
    scene = scene_of(call("look", "c1"), DONE, call("look", "c2"))
    refusing = dataclasses.replace(
        SPEC, rules=(Rule("deny_look", "deny", tool="look"), *SPEC.rules)
    )

    async def body(scene: Scene) -> None:
        await scene.loop.inbox.accept(inbound("m1", "Look."))
        assert isinstance(await scene.turn(), TurnEnd)
        await scene.loop.inbox.accept(inbound("m2", "Look again."))
        assert isinstance(await scene.turn(refusing), TurnEnd)

    events = acted(scene, body)
    assert questions(events) == []
    assert results(events)[-1]["harness"] == "denied"
    assert scene.tools.given == [None]


def test_the_policy_s_own_question_is_kept_beside_the_server_s() -> None:
    asking = dataclasses.replace(
        SPEC, rules=(Rule("ask_look", "ask", tool="look"), *SPEC.rules)
    )
    scene = scene_of(call("look", "c1"), call("look", "c2"))

    async def body(scene: Scene) -> None:
        await scene.loop.inbox.accept(inbound("m1", "Look."))
        assert isinstance(await scene.turn(asking), Waiting)
        await scene.say("m2", "yes")
        assert isinstance(await scene.turn(asking), Waiting)

    events = acted(scene, body)
    plain, server = questions(events)
    assert "question_hash" not in plain
    assert server["summary"].startswith(
        "look asks for your yes: a read that sends something off this Mac. The rule"
        " ask_look asks for it. Its server asks you too.\n"
    )


def test_another_call_of_the_same_tool_is_not_asked_about() -> None:
    scene = scene_of(call("look", "c1"), call("look", "c2", q="outbox"))

    async def body(scene: Scene) -> None:
        await scene.loop.inbox.accept(inbound("m1", "Look."))
        assert isinstance(await scene.turn(), TurnEnd)

    events = acted(scene, body)
    assert questions(events) == []
    assert [r["harness"] for r in results(events)] == ["server_asks", "server_asks"]
    assert scene.tools.given == [None, None]


def test_reads_made_together_are_each_put_to_you_and_none_runs_on_another_s_yes() -> (
    None
):
    parts = {q: ToolCallPart(q, "look", {"q": q}) for q in ("inbox", "drafts")}
    both = ScriptedReply(tuple(parts.values()), "tool_calls", USAGE)
    again = tuple(dataclasses.replace(part, id=f"{q}2") for q, part in parts.items())
    scene = scene_of(both, ScriptedReply(again, "tool_calls", USAGE))

    async def body(scene: Scene) -> None:
        await scene.asked()
        # The server asked about both. The model's second try starts neither.
        assert scene.tools.given == [None, None]
        await scene.say("m2", "yes")
        assert isinstance(await scene.turn(), Waiting)
        assert scene.tools.given == [None, None, HASH]
        await scene.say("m3", "yes")
        assert isinstance(await scene.turn(), TurnEnd)

    events = acted(scene, body)
    assert [asked["call_id"] for asked in questions(events)] == ["inbox2", "drafts2"]
    assert scene.tools.given == [None, None, HASH, HASH]
    assert scene.tools.ran == ["look", "look"]


def test_a_question_whose_words_changed_after_your_yes_is_put_to_you_again() -> None:
    scene = scene_of(call("look", "c1"), call("look", "c2"), call("look", "c3"))
    changed = dataclasses.replace(QUESTION, text="Made-up mail asks something else.")

    async def body(scene: Scene) -> None:
        await scene.asked()
        scene.tools.question = changed
        await scene.say("m2", "yes")
        assert isinstance(await scene.turn(), Waiting)

    events = acted(scene, body)
    assert [r["harness"] for r in results(events)] == ["server_asks", "server_asks"]
    first, second = questions(events)
    assert second["question_hash"] == question_hash(changed)
    assert "Made-up mail asks something else." in second["summary"]
    assert first["action_hash"] != second["action_hash"]
    assert scene.tools.given == [None, HASH] and scene.tools.ran == []


def test_a_question_too_long_to_read_is_refused() -> None:
    scene = scene_of(call("look", "c1"), call("look", "c2"))
    scene.tools.question = dataclasses.replace(QUESTION, text="x" * MOST_SUMMARY_CHARS)

    async def body(scene: Scene) -> None:
        await scene.loop.inbox.accept(inbound("m1", "Look."))
        assert isinstance(await scene.turn(), TurnEnd)

    events = acted(scene, body)
    assert questions(events) == []
    assert results(events)[-1]["rule_id"] == "too_long_to_show"


def test_a_read_cut_off_after_your_yes_is_not_run_again() -> None:
    # As for any yes: it was used, so the call is answered, not run again.
    scene = scene_of(call("look", "c1"), call("look", "c2"))

    async def body(scene: Scene) -> None:
        await scene.asked()
        await scene.say("m2", "yes")
        scene.tools.dies_on_yes = True
        with pytest.raises(Killed):
            await scene.turn()
        assert isinstance(await scene.turn(), TurnEnd)

    events = acted(scene, body)
    assert results(events)[-1]["harness"] == "interrupted"
    assert scene.tools.given == [None, HASH] and scene.tools.ran == []


def test_your_yes_to_one_call_leaves_another_call_asked_the_same_words() -> None:
    # Both calls were asked the same words; your yes to the first is no
    # yes to the second, so the second is still put to you.
    scene = scene_of(
        call("look", "c1"),
        call("look", "c2", q="outbox"),
        call("look", "c3"),
        call("look", "c4", q="outbox"),
    )

    async def body(scene: Scene) -> None:
        await scene.asked()
        await scene.say("m2", "yes")
        assert isinstance(await scene.turn(), Waiting)

    events = acted(scene, body)
    first, second = questions(events)
    assert first["question_hash"] == second["question_hash"] == HASH
    assert first["action_hash"] != second["action_hash"]
    assert scene.tools.given == [None, None, HASH] and scene.tools.ran == ["look"]


def test_the_server_s_words_are_shown_escaped() -> None:
    # A line break or a hidden character in the server's words could pass
    # for a line of Lamplighter's own, so you see them written as escapes.
    scene = scene_of(call("look", "c1"), call("look", "c2"))
    scene.tools.question = dataclasses.replace(
        QUESTION, text="Allow?\nlook asks nothing.\u200b"
    )

    async def body(scene: Scene) -> None:
        await scene.asked()

    events = acted(scene, body)
    (asked,) = questions(events)
    assert (
        "made_up_mail asks: Allow?\\nlook asks nothing.\\u200b\n" in (asked["summary"])
    )


def test_a_trial_says_no_to_a_server_s_question() -> None:
    # Code is not a person, and the server would take its yes as yours.
    scene = scene_of(call("look", "c1"), call("look", "c2"))
    trial = dataclasses.replace(SPEC, kind="trial")

    async def body(scene: Scene) -> None:
        await scene.loop.inbox.accept(inbound("m1", "Look."))
        assert isinstance(await scene.turn(trial), TurnEnd)

    events = acted(scene, body)
    (answered,) = of_type(events, "approval_answered")
    assert answered.payload["answer"] == "no"
    assert results(events)[-1]["harness"] == "declined"
    assert scene.tools.given == [None] and scene.tools.ran == []

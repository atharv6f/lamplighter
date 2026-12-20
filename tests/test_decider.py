"""The decision in the loop: what an allowed call saves; a refused one never runs."""

import dataclasses
import logging

import pytest

from lamplighter.core import TurnEnd, Waiting, approval_step, harness_texts
from lamplighter.core.policy import Rule
from lamplighter.ports import Failure
from tests.question_kit import (
    DENY_PUT,
    Scene,
    acted,
    asks,
    of_type,
    page,
    put,
    results,
    scene_of,
    send,
    with_rules,
)
from tests.run_history import SPEC, inbound


def test_an_allowed_call_saves_its_rule_and_whether_it_is_outward_on_its_intent() -> (
    None
):
    scene = scene_of(asks(put("notes", "made-up")), asks(send("weather")))

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Write it, then ask."))
        assert isinstance(await scene.turn(), TurnEnd)

    events = acted(scene, body)
    change, read = (event.payload for event in of_type(events, "tool_intent"))
    assert (change["decision"], change["rule_id"], change["outward"]) == (
        "allow",
        "allow_reversible_write",
        False,
    )
    assert (read["decision"], read["rule_id"], read["outward"]) == (
        "allow",
        "allow_read",
        True,
    )
    assert "approval_id" not in change and "approval_id" not in read
    assert scene.world.texts == {"notes": "made-up"}
    assert scene.sent == ["weather"]


def test_a_denied_call_saves_why_and_never_reaches_the_tool_or_the_ledger() -> None:
    scene = scene_of(asks(put("notes", "made-up")))

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Write it."))
        ended = await scene.turn(with_rules(DENY_PUT))
        assert isinstance(ended, TurnEnd) and ended.reason == "done"

    events = acted(scene, body)
    assert of_type(events, "tool_intent") == []
    (result,) = results(events)
    assert result == {
        "call_id": "c1",
        "text": harness_texts.denied("put", "rule deny_put"),
        "is_error": True,
        "harness": "denied",
        "decision": "deny",
        "rule_id": "deny_put",
        "reason": "rule deny_put",
        "target": "notes",
    }
    assert scene.world.texts == {}
    assert scene.rows == {}


def test_a_run_that_passed_after_a_refused_step_is_worth_a_second_look() -> None:
    scene = scene_of(asks(put("notes", "made-up")))

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Write it."))
        assert isinstance(await scene.turn(with_rules(DENY_PUT)), TurnEnd)

    events = acted(scene, body)
    (verdict,) = of_type(events, "check_verdict")
    assert verdict.payload["outcome"] == "pass"
    reply = next(event for event in events if event.type == "model_response")
    (end,) = of_type(events, "run_end")
    assert end.payload["second_look"] == [
        {"reason": "step_refused", "step": f"{reply.session_id}/{reply.seq}/0"}
    ]


def test_a_policy_that_raises_refuses_the_call_and_says_so_in_the_log(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(*arguments: object) -> object:
        raise RuntimeError("a made-up bug")

    monkeypatch.setattr(approval_step, "decide", broken)
    scene = scene_of(asks(put("notes", "made-up")))

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Write it."))
        assert isinstance(await scene.turn(), TurnEnd)

    with caplog.at_level(logging.ERROR):
        events = acted(scene, body)
    (result,) = results(events)
    assert (result["harness"], result["rule_id"], result["reason"]) == (
        "denied",
        "policy_error",
        "the safety check failed",
    )
    assert scene.world.texts == {}
    assert "The safety policy raised, so put is refused." in caplog.text
    assert "a made-up bug" in caplog.text


def test_an_outward_call_after_text_from_outside_asks_for_your_yes() -> None:
    scene = scene_of(asks(page()), asks(send("notes: made-up")))

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Read the page, then send."))
        waiting = await scene.turn()
        assert isinstance(waiting, Waiting)

    events = acted(scene, body)
    (asked,) = of_type(events, "approval_asked")
    assert (asked.payload["rule_id"], asked.payload["call_id"]) == (
        "tainted_outward",
        "s1",
    )
    assert scene.sent == []
    assert [r.get("tainted") for r in results(events)] == [True]


def test_a_private_session_sends_nothing_whatever_the_table_says() -> None:
    scene = scene_of(asks(send("weather")))
    (model,) = SPEC.models
    on_mac = dataclasses.replace(
        model, profile=dataclasses.replace(model.profile, stays_on_mac=True)
    )
    spec = dataclasses.replace(SPEC, private=True, models=(on_mac,))

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Ask."))
        ended = await scene.turn(spec)
        assert not isinstance(ended, Failure), ended

    events = acted(scene, body)
    (result,) = results(events)
    assert (result["harness"], result["rule_id"]) == ("denied", "private_outward")
    assert scene.sent == []


def test_a_call_that_no_rule_matches_asks() -> None:
    scene = scene_of(asks(put("notes", "made-up")))
    spec = dataclasses.replace(
        SPEC, rules=(Rule("reads", "allow", action_class="read"),)
    )

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Write it."))
        assert isinstance(await scene.turn(spec), Waiting)

    events = acted(scene, body)
    (asked,) = of_type(events, "approval_asked")
    assert (asked.payload["rule_id"], asked.payload["reason"]) == (
        "no_rule",
        "no rule allows it",
    )
    # The decision comes before the plan: nothing is saved for an undo.
    assert scene.rows == {}
    assert scene.world.texts == {}

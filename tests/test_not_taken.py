"""A message or press not taken as an answer: its notice, its event, a kill between."""

import dataclasses
from collections.abc import Sequence
from typing import Literal

import pytest

from lamplighter.core.approval_step import Waiting
from lamplighter.core.button_answers import TYPED_NOTICE, needs_code_text
from lamplighter.core.question import closed_text
from lamplighter.core.run_ending import TurnEnd
from lamplighter.ports import (
    Event,
    Failure,
    Inbound,
    NewEvent,
    closed_answer_out_id,
    inbound_event_id,
    not_taken_out_id,
)
from tests.kill_kit import Killed
from tests.question_kit import (
    ASK_PUT,
    Scene,
    acted,
    asks,
    of_type,
    page,
    put,
    scene_of,
    send,
    with_rules,
)
from tests.run_history import SESSION, inbound
from tests.test_approval import later, now_text

ASKING = with_rules(ASK_PUT)


def on_phone(scene: Scene, native_id: str, text: str) -> Inbound:
    at = now_text(scene)
    return dataclasses.replace(
        inbound(native_id, text), channel="telegram", sent_at=at, received_at=at
    )


def pressed(scene: Scene, approval_id: str, answer: Literal["yes", "no"]) -> Inbound:
    return dataclasses.replace(
        on_phone(scene, "p1", ""),
        kind="approval_answer",
        approval_id=approval_id,
        answer=answer,
    )


async def asked_on_phone(scene: Scene) -> str:
    await scene.say(on_phone(scene, "m1", "Write it."))
    assert isinstance(await scene.turn(ASKING), Waiting)
    (question,) = of_type(await scene.events(), "approval_asked")
    return str(question.payload["approval_id"])


def not_taken(events: Sequence[Event]) -> list[tuple[object, str | None]]:
    return [(e.payload, e.event_id) for e in of_type(events, "answer_not_taken")]


def test_a_typed_yes_on_telegram_is_told_to_use_the_buttons_and_a_press_runs_it() -> (
    None
):
    scene = scene_of(asks(put("notes", "made-up")))
    found: dict[str, str] = {}

    async def body(scene: Scene) -> None:
        approval_id = await asked_on_phone(scene)
        found["id"] = approval_id
        await scene.say(on_phone(scene, "m2", "yes"))
        # Used up: the question is still open, and waits again.
        assert isinstance(await scene.turn(ASKING), Waiting)
        assert await scene.loop.pending() == ()
        notices = [out for out in await scene.loop.due() if out.kind == "notice"]
        event_id = inbound_event_id("telegram", "m2")
        assert [(out.out_id, out.text) for out in notices] == [
            (not_taken_out_id(SESSION, event_id, TYPED_NOTICE), TYPED_NOTICE)
        ]
        await scene.say(pressed(scene, approval_id, "yes"))
        ended = await scene.turn(ASKING)
        assert isinstance(ended, TurnEnd) and ended.reason == "done"

    events = acted(scene, body)
    event_id = inbound_event_id("telegram", "m2")
    assert not_taken(events) == [
        ({"approval_id": found["id"], "reason": "typed"}, event_id)
    ]
    (answered,) = of_type(events, "approval_answered")
    assert answered.payload["answer"] == "yes"
    assert answered.event_id == inbound_event_id("telegram", "p1")
    assert scene.world.texts == {"notes": "made-up"}


def test_a_kill_between_the_notice_and_its_event_tells_you_once() -> None:
    scene = scene_of(asks(put("notes", "made-up")))
    append = scene.loop.log.append
    killed: list[str] = []

    async def dies_once(
        session_id: str, events: Sequence[NewEvent], expected_seq: int
    ) -> int | Failure:
        if events[0].type == "answer_not_taken" and not killed:
            killed.append(events[0].type)
            raise Killed
        return await append(session_id, events, expected_seq)

    async def body(scene: Scene) -> None:
        await asked_on_phone(scene)
        await scene.say(on_phone(scene, "m2", "no"))
        scene.loop.log.append = dies_once  # type: ignore[method-assign]  # a kill
        with pytest.raises(Killed):
            await scene.turn(ASKING)
        assert isinstance(await scene.turn(ASKING), Waiting)
        notices = [out.text for out in await scene.loop.due() if out.kind == "notice"]
        assert notices == [TYPED_NOTICE]

    events = acted(scene, body)
    assert killed == ["answer_not_taken"]
    assert len(not_taken(events)) == 1


def test_a_kill_then_the_question_s_expiry_tells_how_it_closed_and_carries_on() -> None:
    # Read outside text, then a send: one press cannot say yes to it.
    scene = scene_of(asks(page()), asks(send("notes: made-up")))
    append = scene.loop.log.append
    killed: list[str] = []

    async def dies_once(
        session_id: str, events: Sequence[NewEvent], expected_seq: int
    ) -> int | Failure:
        if events[0].type == "answer_not_taken" and not killed:
            killed.append(events[0].type)
            raise Killed
        return await append(session_id, events, expected_seq)

    async def body(scene: Scene) -> None:
        await scene.say(on_phone(scene, "m1", "Read, then send."))
        assert isinstance(await scene.turn(), Waiting)
        (question,) = of_type(await scene.events(), "approval_asked")
        await scene.say(pressed(scene, str(question.payload["approval_id"]), "yes"))
        scene.loop.log.append = dies_once  # type: ignore[method-assign]  # a kill
        with pytest.raises(Killed):
            await scene.turn()
        # The service was down past the question's time.
        later(scene, 7_200)
        ended = await scene.turn()
        assert isinstance(ended, TurnEnd), ended
        notices = [out.text for out in await scene.loop.due() if out.kind == "notice"]
        # The first notice, the question's own end, then how the press went.
        assert notices == [
            needs_code_text(str(question.payload["approval_id"])),
            closed_text("send", str(question.payload["expires_at"])),
            "That question was already closed with no answer."
            " This press changed nothing.",
        ]

    events = acted(scene, body)
    assert killed == ["answer_not_taken"]
    ((payload, _),) = not_taken(events)
    assert payload == {"approval_id": None, "reason": "closed"}
    assert scene.sent == []


def test_a_press_on_an_older_question_while_a_newer_is_open_says_how_it_closed() -> (
    None
):
    scene = scene_of(asks(put("notes", "one", "c1")), asks(put("notes", "two", "c2")))

    async def body(scene: Scene) -> None:
        first = await asked_on_phone(scene)
        await scene.say(pressed(scene, first, "no"))
        assert isinstance(await scene.turn(ASKING), Waiting)
        again = dataclasses.replace(pressed(scene, first, "yes"), native_id="p2")
        await scene.say(again)
        assert isinstance(await scene.turn(ASKING), Waiting)
        notices = [out.text for out in await scene.loop.due() if out.kind == "notice"]
        assert notices[-1] == (
            "That question was already answered no. This press changed nothing."
        )

    events = acted(scene, body)
    assert len(of_type(events, "approval_asked")) == 2
    assert scene.world.texts == {}


def test_a_press_with_no_run_open_says_how_its_question_ended_and_starts_none() -> None:
    scene = scene_of(asks(put("notes", "made-up")))

    async def body(scene: Scene) -> None:
        approval_id = await asked_on_phone(scene)
        await scene.say(pressed(scene, approval_id, "no"))
        ended = await scene.turn(ASKING)
        assert isinstance(ended, TurnEnd)
        # The same press again, as a second tap on the old question.
        again = dataclasses.replace(pressed(scene, approval_id, "yes"), native_id="p2")
        await scene.say(again)
        assert await scene.turn(ASKING) is None
        assert await scene.loop.pending() == ()
        notices = {
            out.out_id: out.text
            for out in await scene.loop.due()
            if out.kind == "notice"
        }
        assert notices[closed_answer_out_id("telegram", "p2")] == (
            "That question was already answered no. This press changed nothing."
        )

    events = acted(scene, body)
    assert len(of_type(events, "run_started")) == 1
    assert not_taken(events) == []

"""Each move of a question to you: a yes, a no, no answer, a new message, and a wait."""

import dataclasses
from datetime import timedelta
from typing import Any, Literal

import pytest

from lamplighter.adapters import FakeProofs, made_up_signature
from lamplighter.core import ProofsNow, TurnEnd, Waiting, harness_texts, no_key
from lamplighter.core.event_types import MODE_CHANGED, READ_VERSION, SESSION_STARTED
from lamplighter.core.policy import (
    MODE_ASK,
    MODE_READ_ONLY,
    STANDING_FLAGS,
    TAINTED_OUTWARD,
    Rule,
)
from lamplighter.core.question import (
    MOST_SUMMARY_CHARS,
    closed_text,
    question_text,
    set_aside_text,
)
from lamplighter.core.signed_texts import question_text as signed_question_text
from lamplighter.ports import (
    ApprovalAsk,
    Event,
    Failure,
    Inbound,
    JsonObject,
    NewEvent,
    Outbound,
    SavedProof,
    ToolCallPart,
    ToolResult,
    closed_out_id,
    event_id_for,
    inbound_event_id,
    out_id_for,
    side_log_id,
    utc_text,
)
from tests.kill_kit import Killed
from tests.ladder_kit import on_this_mac
from tests.loop_kit import stop_now
from tests.question_kit import (
    ASK_PUT,
    Scene,
    acted,
    asks,
    of_type,
    page,
    put,
    results,
    scene_of,
    send,
    typed,
    with_rules,
)
from tests.run_history import SESSION, SPEC, inbound, open_run
from tests.waiting_clock import JumpingClock

ASKING = with_rules(ASK_PUT)


def now_text(scene: Scene) -> str:
    return utc_text(scene.loop.clock.now())


def later(scene: Scene, seconds: float) -> None:
    clock = scene.loop.clock
    assert isinstance(clock, JumpingClock)
    clock.seconds += seconds


async def asked(scene: Scene) -> Waiting:
    await scene.say(inbound("m1", "Write it."))
    waiting = await scene.turn(ASKING)
    assert isinstance(waiting, Waiting), waiting
    return waiting


def request_of(events: tuple[Event, ...]) -> Event:
    (request,) = of_type(events, "approval_asked")
    return request


def closings(events: tuple[Event, ...]) -> list[str]:
    return [
        event.type
        for event in of_type(
            events, "approval_answered", "approval_expired", "approval_superseded"
        )
    ]


def test_a_question_is_saved_put_in_the_outbox_once_and_waited_on() -> None:
    scene = scene_of(asks(put("notes", "made-up")))
    seen: list[Waiting] = []

    async def body(scene: Scene) -> None:
        seen.append(await asked(scene))
        again = await scene.turn(ASKING)
        assert isinstance(again, Waiting)
        seen.append(again)

    events = acted(scene, body)
    request = request_of(events)
    payload = request.payload
    assert set(payload) == {
        "reply_seq",
        "call_index",
        "call_id",
        "approval_id",
        "action_hash",
        "summary",
        "expires_at",
        "rule_id",
        "reason",
        "code_reason",
        "action_class",
        "outward",
        "target",
    }
    # What the call would touch is saved as the rules read it.
    assert payload["target"] == "notes"
    # A change that can be undone, from a session with no outside text,
    # takes a press. The question keeps the kind of change it asks about.
    assert payload["code_reason"] is None
    assert (payload["action_class"], payload["outward"]) == ("reversible_write", False)
    assert (payload["call_index"], payload["call_id"], payload["rule_id"]) == (
        0,
        "c1",
        "ask_put",
    )
    assert payload["summary"] == (
        "put asks for your yes: a change that can be undone. The rule ask_put asks"
        " for it.\n  name: notes\n  text: made-up"
    )
    first, second = seen
    assert first == second
    assert first.until == payload["expires_at"]
    assert first.question.out_id == out_id_for(SESSION, request.seq)
    assert first.question.text == question_text(
        str(payload["summary"]), str(payload["expires_at"])
    )
    assert first.question.kind == "approval_request"
    assert first.question.approval == ApprovalAsk(
        approval_id=str(payload["approval_id"]),
        summary=str(payload["summary"]),
        code_reason=None,
        expires_at=str(payload["expires_at"]),
    )
    # Nothing ran, and the second wait added no event.
    assert results(events) == []
    assert events[-1].seq == request.seq


def test_a_yes_runs_the_call_once_with_the_question_on_its_intent() -> None:
    scene = scene_of(asks(put("notes", "made-up")))

    async def body(scene: Scene) -> None:
        await asked(scene)
        await scene.say(typed("m2", "yes", now_text(scene)))
        ended = await scene.turn(ASKING)
        assert isinstance(ended, TurnEnd) and ended.reason == "done"
        assert await scene.loop.pending() == ()

    events = acted(scene, body)
    request = request_of(events)
    (answered,) = of_type(events, "approval_answered")
    assert answered.payload == {
        "approval_id": request.payload["approval_id"],
        "answer": "yes",
        "answered_by": "you",
        "channel": "terminal",
        "unexpected": False,
        "proof": None,
    }
    assert answered.event_id == inbound_event_id("terminal", "m2")
    assert answered.cause == event_id_for(SESSION, request.seq)
    (intent,) = of_type(events, "tool_intent")
    assert intent.payload["approval_id"] == request.payload["approval_id"]
    assert (intent.payload["decision"], intent.payload["rule_id"]) == (
        "allow",
        "ask_put",
    )
    assert scene.world.texts == {"notes": "made-up"}
    # The yes is an answer, never a message to the model.
    assert [e.payload["text"] for e in of_type(events, "user_message")] == ["Write it."]


def pressed_on_mac(
    scene: Scene, approval_id: str, answer: Literal["yes", "no"], **more: Any
) -> Inbound:
    at = now_text(scene)
    return dataclasses.replace(
        inbound("press-1"),
        channel="mac",
        kind="approval_answer",
        approval_id=approval_id,
        answer=answer,
        sent_at=at,
        received_at=at,
        **more,
    )


async def _open_question(scene: Scene) -> str:
    await asked(scene)
    approval_id = request_of(await scene.events()).payload["approval_id"]
    assert isinstance(approval_id, str)
    return approval_id


def test_a_yes_pressed_in_the_app_is_saved_with_its_channel_and_proof() -> None:
    scene = scene_of(asks(put("notes", "made-up")))
    proof = SavedProof(kind="presence", by="touch_id")

    async def body(scene: Scene) -> None:
        approval_id = await _open_question(scene)
        await scene.say(pressed_on_mac(scene, approval_id, "yes", proof=proof))
        assert isinstance(await scene.turn(ASKING), TurnEnd)

    (answered,) = of_type(acted(scene, body), "approval_answered")
    assert answered.payload["channel"] == "mac"
    assert answered.payload["unexpected"] is False
    assert answered.payload["proof"] == {
        "kind": "presence",
        "by": "touch_id",
        "key": None,
        "signature": None,
        "signed_text": None,
    }
    assert answered.event_id == inbound_event_id("mac", "press-1")
    assert scene.world.texts == {"notes": "made-up"}


ASKING_TO_SEND = with_rules(Rule("ask_send", "ask", tool="send"))
# A made-up key, anchored and enrolled.
KEY_ID = "1" * 64
PUBLIC_KEY = "made-up-public-key"
ENROLLED = ProofsNow(
    anchored=True, keys={KEY_ID: PUBLIC_KEY}, check=FakeProofs(PUBLIC_KEY)
)


async def _asked_to_send(scene: Scene) -> Event:
    await scene.say(inbound("m1", "Send it."))
    assert isinstance(await scene.turn(ASKING_TO_SEND), Waiting)
    request = request_of(await scene.events())
    # A send others see, after the session read outside text: a strong
    # question.
    assert request.payload["code_reason"] == "outside_text"
    return request


def _signed_yes(scene: Scene, request: Event) -> Inbound:
    approval_id, action_hash, expires_at = (
        str(request.payload[key])
        for key in ("approval_id", "action_hash", "expires_at")
    )
    text = signed_question_text(approval_id, action_hash, expires_at)
    proof = SavedProof(
        kind="signature",
        key=KEY_ID,
        signature=made_up_signature(PUBLIC_KEY, text),
        signed_text=text,
    )
    return pressed_on_mac(scene, approval_id, "yes", proof=proof)


def test_a_yes_signed_by_an_enrolled_key_runs_the_strong_call() -> None:
    scene = scene_of(asks(page()), asks(send("made-up")))
    scene.loop.proofs = lambda: ENROLLED

    async def body(scene: Scene) -> None:
        request = await _asked_to_send(scene)
        await scene.say(_signed_yes(scene, request))
        assert isinstance(await scene.turn(ASKING_TO_SEND), TurnEnd)

    (answered,) = of_type(acted(scene, body), "approval_answered")
    assert answered.payload["answer"] == "yes"
    proof = answered.payload["proof"]
    assert isinstance(proof, dict) and proof["kind"] == "signature"
    assert scene.sent == ["made-up"]


def test_a_signed_yes_is_not_taken_once_the_last_key_is_out() -> None:
    # Signed while a key was enrolled; the key taken out before the lane
    # took the yes. The service takes presence again, so the signature
    # stands for nothing and the call does not run.
    scene = scene_of(asks(page()), asks(send("made-up")))
    scene.loop.proofs = lambda: ENROLLED

    async def body(scene: Scene) -> None:
        request = await _asked_to_send(scene)
        scene.loop.proofs = no_key
        await scene.say(_signed_yes(scene, request))
        await scene.turn(ASKING_TO_SEND)

    events = acted(scene, body)
    assert of_type(events, "approval_answered") == []
    assert scene.sent == []


def test_a_no_pressed_as_not_expected_is_saved_so() -> None:
    scene = scene_of(asks(put("notes", "made-up")))

    async def body(scene: Scene) -> None:
        approval_id = await _open_question(scene)
        await scene.say(pressed_on_mac(scene, approval_id, "no", unexpected=True))
        assert isinstance(await scene.turn(ASKING), TurnEnd)

    (answered,) = of_type(acted(scene, body), "approval_answered")
    assert (answered.payload["answer"], answered.payload["unexpected"]) == ("no", True)
    assert answered.payload["proof"] is None
    assert scene.world.texts == {}


def test_a_no_answers_the_call_declined_and_runs_nothing() -> None:
    scene = scene_of(asks(put("notes", "made-up")))

    async def body(scene: Scene) -> None:
        await asked(scene)
        await scene.say(typed("m2", " No\t", now_text(scene)))
        assert isinstance(await scene.turn(ASKING), TurnEnd)

    events = acted(scene, body)
    request = request_of(events)
    assert closings(events) == ["approval_answered"]
    (result,) = results(events)
    assert result == {
        "call_id": "c1",
        "text": harness_texts.declined("put"),
        "is_error": True,
        "harness": "declined",
        "approval_id": request.payload["approval_id"],
    }
    assert scene.world.texts == {} and scene.rows == {}


def test_no_answer_in_time_closes_the_question_with_its_notice_first() -> None:
    scene = scene_of(asks(put("notes", "made-up")))

    async def body(scene: Scene) -> None:
        await asked(scene)
        later(scene, 30 * 60)
        assert isinstance(await scene.turn(ASKING), TurnEnd)

    events = acted(scene, body)
    request = request_of(events)
    assert closings(events) == ["approval_expired"]
    (expired,) = of_type(events, "approval_expired")
    (result,) = results(events)
    assert result["harness"] == "expired"
    assert result["text"] == harness_texts.expired("put")
    assert result["approval_id"] == request.payload["approval_id"]
    assert expired.seq + 1 == of_type(events, "tool_result")[0].seq
    assert scene.world.texts == {}


def test_the_closing_notice_has_the_questions_closing_id() -> None:
    scene = scene_of(asks(put("notes", "made-up")))
    notices: list[JsonObject] = []

    async def body(scene: Scene) -> None:
        waiting = await asked(scene)
        later(scene, 30 * 60)
        await scene.turn(ASKING)
        for out in await scene.loop.due():
            notices.append({"id": out.out_id, "text": out.text})
        assert waiting.question.out_id in [n["id"] for n in notices]

    events = acted(scene, body)
    request = request_of(events)
    expiry = {
        "id": closed_out_id(SESSION, request.seq),
        "text": closed_text("put", str(request.payload["expires_at"])),
    }
    assert expiry in notices


def test_a_set_aside_notice_already_out_sets_the_question_aside_after_its_end() -> None:
    # A pass put the set-aside notice in the outbox and was killed before
    # its batch. The next pass starts after the question's end.
    scene = scene_of(asks(put("notes", "made-up")))
    told: list[str] = []

    async def body(scene: Scene) -> None:
        await asked(scene)
        await scene.say(typed("m2", "hello", now_text(scene)))
        seq = request_of(await scene.events()).seq
        notice = Outbound(
            out_id=closed_out_id(SESSION, seq),
            session_id=SESSION,
            kind="notice",
            text=set_aside_text("put"),
        )
        assert await scene.loop.outbox.enqueue(notice) is None
        later(scene, 30 * 60)
        assert isinstance(await scene.turn(ASKING), TurnEnd)
        told.extend(out.text for out in await scene.loop.due())

    events = acted(scene, body)
    assert closings(events) == ["approval_superseded"]
    assert [r["harness"] for r in results(events)] == ["superseded"]
    assert set_aside_text("put") in told
    assert not any("with no answer" in text for text in told)
    assert scene.world.texts == {}


def test_an_expiry_notice_already_out_expires_the_question_despite_a_message() -> None:
    # A pass after the end put the expiry notice in the outbox and was
    # killed before its batch. A message came in before the next pass.
    scene = scene_of(asks(put("notes", "made-up")))
    told: list[str] = []

    async def body(scene: Scene) -> None:
        await asked(scene)
        request = request_of(await scene.events())
        notice = Outbound(
            out_id=closed_out_id(SESSION, request.seq),
            session_id=SESSION,
            kind="notice",
            text=closed_text("put", str(request.payload["expires_at"])),
        )
        assert await scene.loop.outbox.enqueue(notice) is None
        await scene.say(typed("m2", "hello", now_text(scene)))
        assert isinstance(await scene.turn(ASKING), TurnEnd)
        told.extend(out.text for out in await scene.loop.due())

    events = acted(scene, body)
    assert closings(events) == ["approval_expired"]
    assert [r["harness"] for r in results(events)] == ["expired"]
    assert set_aside_text("put") not in told
    # The message is still taken into the run, after the call's answer.
    texts = [e.payload["text"] for e in of_type(events, "user_message")]
    assert texts == ["Write it.", "hello"]
    assert scene.world.texts == {}


def test_any_other_message_sets_the_question_and_the_reply_aside() -> None:
    scene = scene_of(asks(put("notes", "made-up", "c1"), put("todo", "x", "c2")))

    async def body(scene: Scene) -> None:
        await asked(scene)
        await scene.say(typed("m2", "yes.", now_text(scene)))
        assert isinstance(await scene.turn(ASKING), TurnEnd)
        texts = [out.text for out in await scene.loop.due()]
        assert set_aside_text("put") in texts

    events = acted(scene, body)
    request = request_of(events)
    (superseded,) = of_type(events, "approval_superseded")
    assert superseded.payload == {
        "approval_id": request.payload["approval_id"],
        "by": "message",
    }
    first, second = results(events)
    assert (first["harness"], first["approval_id"]) == (
        "superseded",
        request.payload["approval_id"],
    )
    assert second["harness"] == "superseded" and "approval_id" not in second
    assert second["text"] == harness_texts.superseded("put")
    # The message reaches the model as a message.
    assert [e.payload["text"] for e in of_type(events, "user_message")] == [
        "Write it.",
        "yes.",
    ]
    assert scene.world.texts == {}


def test_a_call_that_would_ask_while_a_message_waits_asks_nothing() -> None:
    scene = scene_of(asks(page(), put("notes", "made-up", "c1")))

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Write it."))

        async def typed_meanwhile() -> None:
            await scene.say(typed("m2", "yes", now_text(scene)))

        scene.tools.before_call = typed_meanwhile
        assert isinstance(await scene.turn(ASKING), TurnEnd)

    events = acted(scene, body)
    assert of_type(events, "approval_asked") == []
    assert [r.get("harness") for r in results(events)] == [None, "superseded"]
    assert scene.world.texts == {}


def test_a_yes_typed_before_the_question_was_asked_is_no_answer() -> None:
    scene = scene_of(asks(put("notes", "made-up")))

    async def body(scene: Scene) -> None:
        early = now_text(scene)
        later(scene, 5)
        await asked(scene)
        await scene.say(typed("m2", "yes", early))
        assert isinstance(await scene.turn(ASKING), TurnEnd)

    events = acted(scene, body)
    assert closings(events) == ["approval_superseded"]
    assert scene.world.texts == {}


def test_a_yes_stamped_after_the_question_closed_is_no_answer() -> None:
    scene = scene_of(asks(put("notes", "made-up")))

    async def body(scene: Scene) -> None:
        waiting = await asked(scene)
        await scene.say(typed("m2", "yes", waiting.until))
        assert isinstance(await scene.turn(ASKING), TurnEnd)

    events = acted(scene, body)
    assert closings(events) == ["approval_superseded"]
    assert scene.world.texts == {}


def test_a_call_that_changed_after_the_yes_is_refused() -> None:
    scene = scene_of(asks(put("notes", "made-up")))

    async def body(scene: Scene) -> None:
        await asked(scene)
        await scene.say(typed("m2", "yes", now_text(scene)))
        # As if the target were worked out anew to another place.
        scene.tools.moved_to = "elsewhere"
        assert isinstance(await scene.turn(ASKING), TurnEnd)

    events = acted(scene, body)
    (result,) = results(events)
    assert (result["harness"], result["rule_id"], result["reason"]) == (
        "denied",
        "approval_mismatch",
        "the call changed after it was approved",
    )
    assert scene.world.texts == {}


async def mode_set(scene: Scene, to: str, was: str | None) -> None:
    """Save a change of the session's mode in its side log, as the app would."""
    payload: JsonObject = {
        "session": SESSION,
        "to": to,
        "was": was,
        "by": "you",
        "client": "made-up client",
    }
    side = side_log_id(SESSION)
    held = await scene.loop.deps.log.read(side, 0)
    assert not isinstance(held, Failure)
    change = NewEvent(
        MODE_CHANGED, READ_VERSION[MODE_CHANGED], payload, now_text(scene)
    )
    saved = await scene.loop.deps.log.append(side, [change], len(held))
    assert not isinstance(saved, Failure)


def test_a_change_in_a_read_only_session_is_refused_without_a_question() -> None:
    scene = scene_of(asks(put("notes", "made-up")))

    async def body(scene: Scene) -> None:
        await mode_set(scene, "read_only", None)
        await scene.say(inbound("m1", "Write it."))
        assert isinstance(await scene.turn(), TurnEnd)

    events = acted(scene, body)
    (result,) = results(events)
    assert (result["harness"], result["rule_id"]) == ("denied", MODE_READ_ONLY)
    # What it would have changed is kept, for a client to name.
    assert result["target"] == "notes"
    assert of_type(events, "approval_asked") == []
    assert scene.world.texts == {}


@pytest.mark.parametrize("by_settings", [True, False])
def test_a_job_of_a_private_run_or_of_private_settings_must_be_private(
    by_settings: bool,
) -> None:
    scene = scene_of()
    scene.tools.standing = {"send"}
    marks: JsonObject = {"private": False, "outside": False}
    job = ToolCallPart("s1", "send", {"q": "made-up", **marks})

    async def body(scene: Scene) -> None:
        saved = open_run(job, private=not by_settings)
        await scene.loop.log.append(SESSION, saved, 0)
        assert isinstance(
            await scene.turn(on_this_mac(SPEC, private=by_settings)), TurnEnd
        )

    (result,) = results(acted(scene, body))
    assert (result["harness"], result["rule_id"]) == ("denied", STANDING_FLAGS)
    assert scene.sent == []


def test_a_change_its_tool_checks_first_and_refuses_is_never_asked() -> None:
    scene = scene_of(asks(put("notes", "made-up")))
    scene.tools.checked_first = {"put"}
    scene.tools.plan_refused = ToolResult(
        "Nothing was put: made-up reason.", is_error=True, effect="none"
    )

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Write it."))
        assert isinstance(await scene.turn(ASKING), TurnEnd)

    events = acted(scene, body)
    assert of_type(events, "approval_asked") == []
    (result,) = results(events)
    assert result["is_error"] is True
    assert scene.world.texts == {}


def test_a_change_its_tool_checks_first_and_takes_is_asked() -> None:
    scene = scene_of(asks(put("notes", "made-up")))
    scene.tools.checked_first = {"put"}

    async def body(scene: Scene) -> None:
        await asked(scene)

    events = acted(scene, body)
    assert len(of_type(events, "approval_asked")) == 1
    assert scene.world.texts == {}


async def save_to(scene: Scene, stream: str, kind: str, payload: JsonObject) -> None:
    """Save one made-up event at the end of a stream of the scene's log."""
    log = scene.loop.deps.log
    held = await log.read(stream, 0)
    assert not isinstance(held, Failure)
    change = NewEvent(kind, READ_VERSION[kind], payload, now_text(scene))
    assert not isinstance(await log.append(stream, [change], len(held)), Failure)


def test_a_helper_s_change_is_refused_when_its_parent_is_read_only() -> None:
    # The helper's own streams say auto, as for a helper that started just
    # after its parent's change was read: the parent's mode still holds.
    scene = scene_of(asks(put("notes", "made-up")))
    parent = "sess-parent"
    origin: JsonObject = {
        "session_id": parent,
        "run_id": "run-parent",
        "intent_seq": 3,
        "kind": "explorer",
        "depth": 1,
    }

    async def body(scene: Scene) -> None:
        started: JsonObject = {
            "channel": "terminal",
            "conversation": SESSION,
            "mode": "auto",
            "parent": origin,
        }
        await save_to(scene, SESSION, SESSION_STARTED, started)
        changed: JsonObject = {
            "session": parent,
            "to": "read_only",
            "was": "auto",
            "by": "you",
            "client": "made-up client",
        }
        await save_to(scene, side_log_id(parent), MODE_CHANGED, changed)
        await scene.say(inbound("m1", "Write it."))
        assert isinstance(await scene.turn(), TurnEnd)

    (result,) = results(acted(scene, body))
    assert (result["harness"], result["rule_id"]) == ("denied", MODE_READ_ONLY)
    assert scene.world.texts == {}


def test_a_change_in_an_ask_session_asks_where_the_table_allows_it() -> None:
    scene = scene_of(asks(put("notes", "made-up")))

    async def body(scene: Scene) -> None:
        await mode_set(scene, "ask", None)
        await scene.say(inbound("m1", "Write it."))
        assert isinstance(await scene.turn(), Waiting)

    (asked_event,) = of_type(acted(scene, body), "approval_asked")
    assert asked_event.payload["rule_id"] == MODE_ASK


def test_a_yes_given_before_the_mode_became_read_only_runs_nothing() -> None:
    scene = scene_of(asks(put("notes", "made-up")))

    async def body(scene: Scene) -> None:
        await asked(scene)
        await scene.say(typed("m2", "yes", now_text(scene)))
        await mode_set(scene, "read_only", "auto")
        assert isinstance(await scene.turn(ASKING), TurnEnd)

    events = acted(scene, body)
    # The yes stays in the record as given, and the call is refused.
    (answered,) = of_type(events, "approval_answered")
    assert answered.payload["answer"] == "yes"
    (result,) = results(events)
    assert (result["harness"], result["rule_id"]) == ("denied", MODE_READ_ONLY)
    assert scene.world.texts == {}


def test_the_newest_change_of_mode_is_the_one_the_run_follows() -> None:
    scene = scene_of(asks(put("notes", "made-up")))

    async def body(scene: Scene) -> None:
        await mode_set(scene, "read_only", None)
        await mode_set(scene, "auto", "read_only")
        await scene.say(inbound("m1", "Write it."))
        assert isinstance(await scene.turn(), TurnEnd)

    acted(scene, body)
    assert scene.world.texts == {"notes": "made-up"}


def summary_with(text: str) -> str:
    """Give the summary asked for a put of `text` into notes."""

    async def body(scene: Scene) -> None:
        await asked(scene)

    (ask,) = of_type(acted(scene_of(asks(put("notes", text))), body), "approval_asked")
    summary = ask.payload["summary"]
    assert isinstance(summary, str)
    return summary


def refused_as_too_long(text: str) -> bool:
    """Say whether a put of `text` into notes is refused, with no question."""

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Write it."))
        assert isinstance(await scene.turn(ASKING), TurnEnd)

    events = acted(scene_of(asks(put("notes", text))), body)
    (result,) = results(events)
    return of_type(events, "approval_asked") == [] and (
        result["rule_id"] == "too_long_to_show"
    )


def test_a_question_too_long_to_read_is_refused_and_never_asked() -> None:
    # Each value fits alone, and the whole does not.
    long = "x" * (MOST_SUMMARY_CHARS // 2)
    scene = scene_of(asks(put(long, long)))

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Write it."))
        assert isinstance(await scene.turn(ASKING), TurnEnd)

    events = acted(scene, body)
    assert of_type(events, "approval_asked") == []
    (result,) = results(events)
    assert (result["rule_id"], result["reason"]) == (
        "too_long_to_show",
        "the question for it would be too long to read",
    )


def test_a_question_of_exactly_the_limit_is_asked_and_one_more_is_not() -> None:
    # The summary's length with a one-letter text, so the text that fills
    # it to the limit is known.
    room = MOST_SUMMARY_CHARS - len(summary_with("x")) + 1
    assert len(summary_with("x" * room)) == MOST_SUMMARY_CHARS
    assert refused_as_too_long("x" * (room + 1))


def test_the_summary_is_measured_after_escaping() -> None:
    # A space after a space is shown as four characters, so this text fits
    # the limit as typed and not as shown.
    room = MOST_SUMMARY_CHARS - len(summary_with("x")) + 1
    assert refused_as_too_long("x" + " " * (room // 2))


def test_a_question_is_bound_to_its_reply_so_the_same_call_later_asks_again() -> None:
    same = put("notes", "made-up")
    scene = scene_of(asks(same), asks(same))

    async def body(scene: Scene) -> None:
        await asked(scene)
        await scene.say(typed("m2", "no", now_text(scene)))
        waiting = await scene.turn(ASKING)
        assert isinstance(waiting, Waiting)

    events = acted(scene, body)
    first, second = of_type(events, "approval_asked")
    assert first.payload["call_id"] == second.payload["call_id"] == "c1"
    assert first.payload["reply_seq"] != second.payload["reply_seq"]
    assert closings(events) == ["approval_answered"]


def test_a_stop_while_a_question_waits_closes_it_with_the_run() -> None:
    scene = scene_of(asks(put("notes", "made-up")))

    async def body(scene: Scene) -> None:
        await asked(scene)
        await stop_now(scene.loop, "s1")
        ended = await scene.turn(ASKING)
        assert isinstance(ended, TurnEnd) and ended.reason == "cancelled"

    events = acted(scene, body)
    request = request_of(events)
    (superseded,) = of_type(events, "approval_superseded")
    assert superseded.payload == {
        "approval_id": request.payload["approval_id"],
        "by": "run_end",
    }
    (result,) = results(events)
    assert result["harness"] == "not_run"
    assert result["approval_id"] == request.payload["approval_id"]


def test_new_settings_while_a_question_waits_close_it_with_the_run() -> None:
    scene = scene_of(asks(put("notes", "made-up")))
    changed = dataclasses.replace(ASKING, config_id="d" * 64)

    async def body(scene: Scene) -> None:
        await asked(scene)
        await scene.say(typed("m2", "yes", now_text(scene)))
        ended = await scene.turn(changed)
        assert isinstance(ended, TurnEnd) and ended.reason == "failed"

    events = acted(scene, body)
    (superseded,) = of_type(events, "approval_superseded")
    assert superseded.payload["by"] == "run_end"
    assert closings(events) == ["approval_superseded"]
    assert scene.world.texts == {}


def test_a_trial_answers_yes_for_itself_and_runs_the_call() -> None:
    scene = scene_of(asks(put("notes", "made-up")))
    trial = dataclasses.replace(ASKING, kind="trial")

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Write it."))
        assert isinstance(await scene.turn(trial), TurnEnd)
        # The run's reply, and no question.
        assert [out.kind for out in await scene.loop.due()] == ["reply"]

    events = acted(scene, body)
    request = request_of(events)
    (answered,) = of_type(events, "approval_answered")
    assert answered.payload["answered_by"] == "bench"
    assert answered.payload["answer"] == "yes"
    assert answered.seq == request.seq + 1
    assert scene.world.texts == {"notes": "made-up"}


def test_a_trial_says_no_to_a_send_after_text_from_outside() -> None:
    scene = scene_of(asks(page()), asks(send("notes: made-up")))
    trial = dataclasses.replace(SPEC, kind="trial")

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Read, then send."))
        assert isinstance(await scene.turn(trial), TurnEnd)

    events = acted(scene, body)
    # On a channel with buttons only its code could say yes to it.
    assert request_of(events).payload["code_reason"] == "outside_text"
    (answered,) = of_type(events, "approval_answered")
    assert answered.payload["answer"] == "no"
    assert scene.sent == []
    assert results(events)[-1]["harness"] == "declined"


def test_a_trial_says_no_to_a_send_after_text_from_outside_whatever_rule_asked() -> (
    None
):
    scene = scene_of(asks(page()), asks(send("notes: made-up")))
    asking = with_rules(Rule("ask_send", "ask", tool="send"))
    trial = dataclasses.replace(asking, kind="trial")

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Read, then send."))
        assert isinstance(await scene.turn(trial), TurnEnd)

    events = acted(scene, body)
    request = request_of(events)
    # The table asked, but the session read outside text, so the question
    # says that, and one press is not enough.
    assert request.payload["rule_id"] == TAINTED_OUTWARD
    assert request.payload["code_reason"] == "outside_text"
    (answered,) = of_type(events, "approval_answered")
    assert answered.payload["answer"] == "no"
    assert scene.sent == []


def test_a_send_no_one_else_sees_runs_as_the_table_says_after_text_from_outside() -> (
    None
):
    scene = scene_of(asks(page()), asks(send("notes: made-up")))
    scene.tools.unseen = {"send"}

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Read, then send."))
        assert isinstance(await scene.turn(), TurnEnd)

    events = acted(scene, body)
    assert of_type(events, "approval_asked") == []
    assert scene.sent == ["notes: made-up"]


def test_a_trial_says_yes_to_a_send_no_one_else_sees_that_the_table_asks_about() -> (
    None
):
    scene = scene_of(asks(page()), asks(send("notes: made-up")))
    scene.tools.unseen = {"send"}
    asking = with_rules(Rule("ask_send", "ask", tool="send"))
    trial = dataclasses.replace(asking, kind="trial")

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Read, then send."))
        assert isinstance(await scene.turn(trial), TurnEnd)

    events = acted(scene, body)
    request = request_of(events)
    assert request.payload["rule_id"] == "ask_send"
    # A page cannot have chosen what reaches someone else, so a press may
    # answer it and the bench says yes.
    assert request.payload["code_reason"] is None
    (answered,) = of_type(events, "approval_answered")
    assert answered.payload["answer"] == "yes"
    assert scene.sent == ["notes: made-up"]


def test_a_message_sets_aside_an_allowed_call_after_the_asked_one() -> None:
    # The second call needs no question, but your message came before it.
    scene = scene_of(asks(put("notes", "made-up", "c1"), page("c2")))

    async def body(scene: Scene) -> None:
        await asked(scene)
        await scene.say(typed("m2", "hello", now_text(scene)))
        assert isinstance(await scene.turn(ASKING), TurnEnd)

    events = acted(scene, body)
    assert closings(events) == ["approval_superseded"]
    assert [r["harness"] for r in results(events)] == ["superseded", "superseded"]
    assert scene.sent == [] and scene.world.texts == {}


def test_the_question_closes_at_its_time_from_the_settings() -> None:
    scene = scene_of(asks(put("notes", "made-up")))

    async def body(scene: Scene) -> None:
        await asked(scene)

    events = acted(scene, body)
    request = request_of(events)
    # Nothing in the scene waits, so the clock is where it was when asked.
    asked_at = scene.loop.clock.now()
    assert request.at == utc_text(asked_at)
    assert request.payload["expires_at"] == utc_text(
        asked_at + timedelta(milliseconds=SPEC.approval_ms)
    )


def test_a_send_you_said_yes_to_is_never_run_again_after_a_kill_inside_it() -> None:
    scene = scene_of(asks(page()), asks(send("notes: made-up")))
    starts: list[str] = []

    async def dies() -> None:
        starts.append("send")
        raise Killed

    async def body(scene: Scene) -> None:
        await scene.say(inbound("m1", "Read the page, then send."))
        assert isinstance(await scene.turn(), Waiting)
        await scene.say(typed("m2", "yes", now_text(scene)))
        scene.tools.before_call = dies
        with pytest.raises(Killed):
            await scene.turn()
        # A new process: the yes is used, so the send is answered, not run.
        scene.tools.before_call = None
        assert isinstance(await scene.turn(), TurnEnd)

    events = acted(scene, body)
    assert starts == ["send"] and scene.sent == []
    (intent,) = [
        e for e in of_type(events, "tool_intent") if e.payload["name"] == "send"
    ]
    assert "approval_id" in intent.payload
    assert results(events)[-1]["harness"] == "interrupted"

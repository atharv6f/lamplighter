"""You answer a question from the app: a press on `mac`, with the answer beside it."""

import asyncio
import hashlib
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest

from lamplighter.adapters import FakeProofs, made_up_signature
from lamplighter.app.link import Feed, OwnParts
from lamplighter.app.link.chat_parts import ChatParts
from lamplighter.app.link.sessions import ACTS
from lamplighter.core import ProofsNow
from lamplighter.core.event_types import ANSWER_SAVED
from lamplighter.core.signed_texts import question_text
from lamplighter.ports import (
    APPROVAL_ANSWERED,
    ApprovalAsk,
    Failure,
    Inbound,
    Outbound,
    SavedProof,
    approval_code,
    inbound_event_id,
    side_log_id,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.clock import utc_text
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from tests.fake_clock import FakeClock
from tests.link.chat_kit import CLIENT, ChatBench, chat_bench, run
from tests.link.feeds import save_made
from tests.link.made_events import SESSION, Log, at
from tests.link.test_project_question import CALL, OTHER

SHOWN = "a" * 64
EXPIRES_AT = at(59)
# A made-up key, anchored and enrolled, and the text a yes to `q1` is
# signed over: its id, the action it showed, and its expiry.
KEY_ID = "1" * 64
PUBLIC_KEY = "made-up-public-key"
ENROLLED = ProofsNow(
    anchored=True, keys={KEY_ID: PUBLIC_KEY}, check=FakeProofs(PUBLIC_KEY)
)
QUESTION_TEXT = question_text("q1", SHOWN, EXPIRES_AT)
PRESS = inbound_event_id("mac", "req-answer")


@pytest.fixture
def bench(tmp_path: Path) -> ChatBench:
    return chat_bench(tmp_path)


def _asking(
    bench: ChatBench,
    code_reason: str | None = None,
    action_class: str = "reversible_write",
) -> Log:
    # A session whose run asks question `q1`, put in the outbox as the
    # lane puts it.
    log = Log()
    events = [log.started(), log.run(), log.asked_model()]
    reply = log.replied(CALL, OTHER)
    asked = log.question(reply.seq, code_reason=code_reason, action_class=action_class)
    events += [reply, asked]
    run(save_made(bench.log, *events))
    put_in_outbox(bench, "q1", code_reason)
    return log


def put_in_outbox(bench: ChatBench, approval_id: str, code_reason: str | None) -> None:
    # The lane puts each question it asks in the outbox, under its session.
    ask = ApprovalAsk(
        approval_id=approval_id,
        summary="put asks for your yes.",
        code_reason=None if code_reason is None else "cannot_undo",
        expires_at="2026-12-01T09:00:59.000Z",
        message_sets_aside=True,
    )
    question = Outbound(
        out_id=hashlib.sha256(approval_id.encode()).hexdigest(),
        session_id=SESSION,
        kind="approval_request",
        text="put asks for your yes.",
        approval=ask,
    )
    assert not isinstance(run(bench.context.outbox.enqueue(question)), Failure)


def _strong(bench: ChatBench) -> Log:
    return _asking(bench, code_reason="cannot_undo", action_class="irreversible")


def _answer(
    bench: ChatBench,
    answer: records.Answer = "yes",
    proof: records.Proof | None = None,
    question: str = "q1",
    shown: str = SHOWN,
    request_id: str = "req-answer",
) -> object:
    params = records.QuestionAnswerParams(
        question=question,
        answer=answer,
        shown=shown,
        proof=proof,
        request_id=request_id,
    )
    return run(bench.runner(ACTS).run("question.answer", params, CLIENT))


def _question(found: object) -> JsonObject:
    assert isinstance(found, dict), found
    question = cast(JsonObject, found)["question"]
    assert isinstance(question, dict), found
    return question


def refused(found: object, reason: str) -> None:
    assert isinstance(found, Refusal), found
    assert found.reason == reason, found


def saved_presses(bench: ChatBench) -> list[Inbound]:
    pending = run(bench.inbox.pending())
    assert not isinstance(pending, Failure), pending
    return [entry.inbound for entry in pending]


def _saved_answers(bench: ChatBench) -> list[JsonObject]:
    side = bench.events(side_log_id(SESSION))
    return [event.payload for event in side if event.type == ANSWER_SAVED]


def nothing_saved(bench: ChatBench) -> None:
    assert saved_presses(bench) == [] and _saved_answers(bench) == []
    assert bench.requests() == 0


def test_a_yes_is_saved_as_a_press_with_the_answer_beside_it(bench: ChatBench) -> None:
    _asking(bench)
    question = _question(_answer(bench))
    (press,) = saved_presses(bench)
    assert (press.channel, press.conversation, press.kind) == (
        "mac",
        SESSION,
        "approval_answer",
    )
    assert (press.approval_id, press.answer, press.proof) == ("q1", "yes", None)
    assert _saved_answers(bench) == [
        {
            "session": SESSION,
            "approval_id": "q1",
            "answer": "yes",
            "channel": "mac",
            "press": PRESS,
        }
    ]
    # No lane took it in the test, so it is still open with the answer waiting.
    assert question["ending"] is None
    waiting = question["answer_waiting"]
    assert isinstance(waiting, dict) and waiting["answer"] == "yes"
    assert bench.service.woken == ["lanes"]


def test_not_expected_is_a_no_that_says_so(bench: ChatBench) -> None:
    _asking(bench)
    _answer(bench, answer="unexpected")
    (press,) = saved_presses(bench)
    assert (press.answer, press.unexpected) == ("no", True)
    assert [saved["answer"] for saved in _saved_answers(bench)] == ["unexpected"]


def test_a_question_never_asked_is_not_open(bench: ChatBench) -> None:
    _asking(bench)
    refused(_answer(bench, question="q9"), "not_open")
    nothing_saved(bench)


def test_a_question_that_closed_is_not_open(bench: ChatBench) -> None:
    log = _asking(bench)
    payload: JsonObject = {
        "approval_id": "q1",
        "answer": "no",
        "answered_by": "you",
        "channel": "telegram",
        "unexpected": False,
        "proof": None,
    }
    run(save_made(bench.log, log.in_run(APPROVAL_ANSWERED, payload)))
    refused(_answer(bench), "not_open")
    nothing_saved(bench)


def test_an_earlier_question_of_the_session_is_not_open(bench: ChatBench) -> None:
    # The session's open question is another one now.
    _asking(bench)
    put_in_outbox(bench, "q0", None)
    refused(_answer(bench, question="q0"), "not_open")
    nothing_saved(bench)


def test_a_proof_of_a_kind_not_taken_now_is_refused(bench: ChatBench) -> None:
    # Once a key is anchored, only a signature is taken.
    _strong(bench)
    bench.service.proofs = ENROLLED
    touched = records.PresenceProof(kind="presence", by="touch_id")
    refused(_answer(bench, proof=touched), "proof_refused")
    code = records.CodeProof(kind="code", code=approval_code("q1"))
    refused(_answer(bench, proof=code), "proof_refused")
    nothing_saved(bench)


def signature(text: str = QUESTION_TEXT, key: str = KEY_ID) -> records.Proof:
    signature = made_up_signature(PUBLIC_KEY, text)
    return records.SignatureProof(kind="signature", key=key, signature=signature)


def test_a_yes_signed_by_an_enrolled_key_is_saved_with_the_text_it_signed(
    bench: ChatBench,
) -> None:
    _strong(bench)
    bench.service.proofs = ENROLLED
    question = _question(_answer(bench, proof=signature()))
    (press,) = saved_presses(bench)
    assert press.proof == SavedProof(
        kind="signature",
        key=KEY_ID,
        signature=made_up_signature(PUBLIC_KEY, QUESTION_TEXT),
        signed_text=QUESTION_TEXT,
    )
    # The use is counted, when the yes came, and the question as sent
    # says only a signature is taken now.
    assert bench.service.keys_used == [(KEY_ID, utc_text(bench.clock.now()))]
    assert question["accepts"] == ["signature"]


@pytest.mark.parametrize(
    "proof",
    [
        # Over the text of another question.
        signature(question_text("q0", SHOWN, EXPIRES_AT)),
        # Over this question, as it showed another action.
        signature(question_text("q1", "b" * 64, EXPIRES_AT)),
        # By a key that is not enrolled.
        signature(key="2" * 64),
    ],
)
def test_a_signature_that_is_not_good_for_this_question_is_refused(
    bench: ChatBench, proof: records.Proof
) -> None:
    _strong(bench)
    bench.service.proofs = ENROLLED
    refused(_answer(bench, proof=proof), "proof_refused")
    nothing_saved(bench)
    assert bench.service.keys_used == []


def test_a_signed_yes_whose_use_cannot_be_counted_saves_nothing(
    bench: ChatBench,
) -> None:
    _strong(bench)
    bench.service.proofs = ENROLLED
    bench.service.key_file_fails = Failure(
        kind="unavailable", effect="none", message="made up", source="KeyFile/test"
    )
    found = _answer(bench, proof=signature())
    assert found == bench.service.key_file_fails
    nothing_saved(bench)


def test_a_signed_yes_too_large_to_save_counts_no_use(bench: ChatBench) -> None:
    _strong(bench)
    bench.service.proofs = ENROLLED
    chat = replace(bench.context.own.get(ChatParts), max_record_bytes=1)
    bench.context = replace(bench.context, own=OwnParts([chat]))
    found = _answer(bench, proof=signature())
    assert isinstance(found, Refusal), found
    assert bench.service.keys_used == []
    nothing_saved(bench)


def test_a_question_that_changed_since_you_saw_it_is_refused(bench: ChatBench) -> None:
    _asking(bench)
    refused(_answer(bench, shown="b" * 64), "changed_since_shown")
    nothing_saved(bench)


def test_a_second_answer_while_the_first_waits_changes_nothing(
    bench: ChatBench,
) -> None:
    _asking(bench)
    _answer(bench)
    refused(_answer(bench, answer="no", request_id="req-other"), "not_open")
    assert len(saved_presses(bench)) == 1 and len(_saved_answers(bench)) == 1


def test_a_repeat_saves_nothing_more_and_gives_the_question_as_it_now_is(
    bench: ChatBench,
) -> None:
    log = _asking(bench)
    _answer(bench)
    # The lane takes the press: the question closes with the answer.
    payload: JsonObject = {
        "approval_id": "q1",
        "answer": "yes",
        "answered_by": "you",
        "channel": "mac",
        "unexpected": False,
        "proof": None,
    }
    run(save_made(bench.log, log.in_run(APPROVAL_ANSWERED, payload)))
    question = _question(_answer(bench))
    assert (question["ending"], question["answer_waiting"]) == ("yes", None)
    assert len(saved_presses(bench)) == 1 and bench.requests() == 1


def test_a_yes_to_a_strong_question_needs_its_proof(bench: ChatBench) -> None:
    _strong(bench)
    refused(_answer(bench), "proof_needed")
    nothing_saved(bench)


def test_a_yes_takes_a_proof_as_your_setting_says(bench: ChatBench) -> None:
    _asking(bench)
    bench.service.proofs = ProofsNow(asked_at="all")
    refused(_answer(bench), "proof_needed")
    nothing_saved(bench)
    by_password = records.PresenceProof(by="mac_password")
    _answer(bench, proof=by_password)
    (press,) = saved_presses(bench)
    assert press.proof == SavedProof(kind="presence", by="mac_password")


def test_with_no_authentication_asked_a_press_answers_a_strong_question(
    bench: ChatBench,
) -> None:
    _strong(bench)
    bench.service.proofs = ProofsNow(asked_at="never")
    _answer(bench)
    (press,) = saved_presses(bench)
    assert (press.answer, press.proof) == ("yes", None)


def test_a_yes_to_a_strong_question_is_saved_with_its_presence(
    bench: ChatBench,
) -> None:
    _strong(bench)
    question = _question(
        _answer(bench, proof=records.PresenceProof(kind="presence", by="touch_id"))
    )
    (press,) = saved_presses(bench)
    assert press.proof == SavedProof(kind="presence", by="touch_id")
    # The question as sent says what proofs a yes takes now.
    assert question["accepts"] == ["presence", "code"]


def test_the_question_s_own_code_is_a_proof(bench: ChatBench) -> None:
    _strong(bench)
    code = records.CodeProof(kind="code", code=approval_code("q1"))
    _answer(bench, proof=code)
    (press,) = saved_presses(bench)
    assert press.proof == SavedProof(kind="code")


# Four digits that are not the made-up question's code.
WRONG_CODE = "0000" if approval_code("q1") != "0000" else "1111"


@pytest.mark.parametrize(
    "proof",
    [
        records.CodeProof(kind="code", code=WRONG_CODE),
        records.SignatureProof(kind="signature", key="key-1", signature="c2ln"),
    ],
)
def test_a_wrong_code_or_a_signature_before_any_key_is_refused(
    bench: ChatBench, proof: records.Proof
) -> None:
    _strong(bench)
    refused(_answer(bench, proof=proof), "proof_refused")
    nothing_saved(bench)


def test_a_no_to_a_strong_question_needs_no_proof(bench: ChatBench) -> None:
    _strong(bench)
    _answer(bench, answer="no")
    (press,) = saved_presses(bench)
    assert (press.answer, press.proof) == ("no", None)


def test_a_yes_to_a_question_a_press_answers_keeps_no_proof(bench: ChatBench) -> None:
    _asking(bench)
    _answer(bench, proof=records.PresenceProof(kind="presence", by="touch_id"))
    (press,) = saved_presses(bench)
    assert press.proof is None


def test_in_safe_mode_an_answer_is_refused(bench: ChatBench) -> None:
    _asking(bench)
    bench.service.safe = True
    refused(_answer(bench), "safe_mode")
    nothing_saved(bench)


class _Asleep(FakeClock):
    # A clock whose sleeps take real time, so the act's wait lasts while a
    # made-up lane takes the press.
    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)


_TAKEN: JsonObject = {
    "approval_id": "q1",
    "answer": "yes",
    "answered_by": "you",
    "channel": "mac",
    "unexpected": False,
    "proof": None,
}


def test_the_answer_shows_the_question_closed_when_a_lane_takes_it_in_time(
    bench: ChatBench,
) -> None:
    log = _asking(bench)
    feed = Feed(replace(bench.context.feed.parts, clock=_Asleep()), 0)
    bench.context = replace(bench.context, feed=feed)
    taken = log.in_run(APPROVAL_ANSWERED, _TAKEN)

    async def lane() -> None:
        # As the lane does: it finds the press, then saves the answer.
        while not await bench.inbox.pending():
            await asyncio.sleep(0.01)
        await feed.step()
        await save_made(bench.log, taken)
        await feed.step()

    async def both() -> object:
        await feed.step()
        took = asyncio.create_task(lane())
        params = records.QuestionAnswerParams(
            question="q1", answer="yes", shown=SHOWN, request_id="req-answer"
        )
        found = await bench.runner(ACTS).run("question.answer", params, CLIENT)
        await took
        return found

    question = _question(asyncio.run(both()))
    assert (question["ending"], question["answer_waiting"]) == ("yes", None)

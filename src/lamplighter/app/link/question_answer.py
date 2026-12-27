"""`question.answer`: your answer from the app, saved as a press, then waited on.

The link checks the answer and saves it as a press on `mac`, with
`answer_saved` in the question's side log, in one transaction. The lane
takes the press as it takes one from the phone, and checks a yes's proof
again as it does. The act then waits a moment for the lane, and answers
with the question as it then is: closed, or still open with the answer
waiting.
"""

from dataclasses import replace
from typing import Literal

from lamplighter.app.link.act_runner import Plan, Saved
from lamplighter.app.link.chat_parts import ChatParts
from lamplighter.app.link.context import LinkContext
from lamplighter.app.link.folding import built_fold, session_events
from lamplighter.app.link.mac_rows import MAC_CHANNEL, MAC_SENDER, unfit
from lamplighter.app.link.question_changes import changes_in
from lamplighter.core import ProofsNow
from lamplighter.core.changed_call import changed_hash
from lamplighter.core.event_types import ANSWER_SAVED, READ_VERSION
from lamplighter.core.link import SessionFold, now_of, question_as_sent, timeline_of
from lamplighter.core.signed_texts import question_text
from lamplighter.ports import (
    ActChange,
    ChangedCall,
    Failure,
    Inbound,
    NewEvent,
    SavedProof,
    SideLogEvents,
    approval_code,
    inbound_event_id,
    utc_text,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal, refusal
from lamplighter.ports.owner_wire import to_wire

_NOT_OPEN = "That question is not open. Your answer changed nothing."
_ALREADY_SAVED = (
    "An answer to that question is already saved and waits to be taken."
    " Your answer changed nothing."
)
_CHANGED = "The question changed since you saw it. Look again."
_ONLY_A_YES = "changes: only a yes takes them."
_PROOF_NEEDED = "A yes to this question needs its proof."
_PROOF_REFUSED = "That proof is not one this service takes for this question."
# How long the act waits for a lane to take the answer, in seconds.
_TAKEN_WITHIN = 2.0


async def question_answer(
    context: LinkContext, params: records.QuestionAnswerParams, client: str
) -> Plan | Refusal | Failure:
    """Plan the save of your answer: the press, and `answer_saved` beside it.

    Refused at once is what could never be taken: a question that is not
    open, one that changed since you saw it, a yes to a strong question
    without a proof the service takes now, and a second answer while the
    first still waits.
    """
    del client
    asked = await _open_question(context, params.question)
    if isinstance(asked, Refusal | Failure):
        return asked
    fold, question = asked
    changes = _changes_of(params, fold, question)
    if isinstance(changes, Refusal):
        return changes
    service = await context.feed.parts.service_now()
    if isinstance(service, Failure):
        return service
    proof = _proof_of(params, question, context.proofs())
    if isinstance(proof, Refusal):
        return proof
    waits = await _answer_waits(context, question.id)
    if isinstance(waits, Failure):
        return waits
    if waits:
        return refusal("not_open", _ALREADY_SAVED)
    now = utc_text(context.clock.now())
    press = _press(params, question, (proof, changes), now)
    problem = unfit(press, context.own.get(ChatParts).max_record_bytes)
    if problem is not None:
        return problem
    # Counted once nothing is left to refuse the yes, before it is saved.
    if proof is not None and proof.key is not None:
        counted = await context.key_used(proof.key, now)
        if counted is not None:
            return counted
    saved = _answer_saved(params, question, now)
    change = ActChange(
        accept=(press,), side_logs=(SideLogEvents(question.session, (saved,)),)
    )
    # What the answer is if no lane takes the press in time.
    waiting = records.WaitingAnswer(answer=params.answer, at=now)
    sent = question_as_sent(
        replace(question, answer_waiting=waiting), now_of(service, (fold,))
    )
    result = records.QuestionAnswerReturns(question=sent, at_pos=0)
    return Plan(Saved(change, result), state="", session_id=question.session)


async def question_with_changes(
    context: LinkContext, params: records.QuestionWithChangesParams
) -> records.QuestionWithChangesReturns | Refusal | Failure:
    """Give what a yes to your version of an open question is bound to."""
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    asked = await _open_question(context, params.question)
    if isinstance(asked, Refusal | Failure):
        return asked
    fold, question = asked
    if params.shown != question.shown:
        return refusal("changed_since_shown", _CHANGED)
    changes = changes_in(fold, params.changes)
    if isinstance(changes, Refusal):
        return changes
    shown = changed_hash(question.shown, changes)
    signs = question.level == "strong" and "signature" in context.proofs().for_questions
    return records.QuestionWithChangesReturns(
        shown=shown,
        sign=question_text(question.id, shown, question.expires_at) if signs else None,
        at_pos=head,
    )


async def after_answer(
    context: LinkContext, params: records.QuestionAnswerParams, answer: JsonObject
) -> JsonObject | Failure:
    """Wake the lanes, wait a moment for one to take the press, and give the question.

    A repeat does the same, as the question as it now is is the act's
    answer. A question still open has its answer waiting, and its ending
    comes on the stream.
    """
    context.own.get(ChatParts).wake_lanes()
    saved = answer["question"]
    assert isinstance(saved, dict), saved
    session_id = saved["session"]
    assert isinstance(session_id, str), session_id
    press = inbound_event_id(MAC_CHANNEL, params.request_id)
    await _taken_or_waited(context, session_id, params.question, press)
    found = await _as_it_now_is(context, session_id, params.question)
    # A session deleted since the save no longer holds the question: the
    # answer saved with the act is the last word on it.
    return answer if found is None else found


async def _open_question(
    context: LinkContext, question_id: str
) -> tuple[SessionFold, records.Question] | Refusal | Failure:
    # The question's session is the one it was put in the outbox for, a
    # helper's own included, and the question must be its open one.
    session_id = await context.outbox.session_of_approval(question_id)
    if isinstance(session_id, Failure):
        return session_id
    if session_id is None:
        return refusal("not_open", _NOT_OPEN)
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    parts = context.feed.parts
    fold = await built_fold(parts.log, parts.outside, session_id, head + 1)
    if isinstance(fold, Failure):
        return fold
    question = fold.question
    if question is None or question.id != question_id:
        return refusal("not_open", _NOT_OPEN)
    return fold, question


def _changes_of(
    params: records.QuestionAnswerParams, fold: SessionFold, question: records.Question
) -> tuple[ChangedCall, ...] | Refusal:
    # What you changed first, once the answer is known to be to what was shown
    # with those changes in it.
    changes = changes_in(fold, params.changes or ())
    if isinstance(changes, Refusal):
        return changes
    if changes and params.answer != "yes":
        return refusal("bad_request", _ONLY_A_YES)
    if params.shown != changed_hash(question.shown, changes):
        return refusal("changed_since_shown", _CHANGED)
    return changes


def _proof_of(
    params: records.QuestionAnswerParams,
    question: records.Question,
    proofs: ProofsNow,
) -> SavedProof | None | Refusal:
    # The proof saved with the press. Only a yes to a strong question needs
    # one, and only one of a kind taken now, which is checked here. A
    # signature is saved with the text it is over, so the lane, and any
    # later look, can check it again.
    if params.answer != "yes" or question.level != "strong":
        return None
    proof = params.proof
    if proof is None:
        return refusal("proof_needed", _PROOF_NEEDED)
    if proof.kind not in proofs.for_questions:
        return refusal("proof_refused", _PROOF_REFUSED)
    # Over what was shown, which was checked to hold what you changed.
    signed = question_text(question.id, params.shown, question.expires_at)
    match proof:
        case records.PresenceProof():
            return SavedProof(kind="presence", by=proof.by)
        case records.CodeProof() if proof.code == approval_code(question.id):
            return SavedProof(kind="code")
        case records.SignatureProof() if proofs.signed(
            proof.key, proof.signature, signed
        ):
            return SavedProof(
                kind="signature",
                key=proof.key,
                signature=proof.signature,
                signed_text=signed,
            )
        case _:
            # A wrong code, or a signature that is not good for this question.
            return refusal("proof_refused", _PROOF_REFUSED)


async def _answer_waits(context: LinkContext, question_id: str) -> bool | Failure:
    # The inbox is what the lane acts on, and it also holds a press from
    # the phone, which saves no `answer_saved`.
    pending = await context.inbox.pending()
    if isinstance(pending, Failure):
        return pending
    return any(
        entry.inbound.kind == "approval_answer"
        and entry.inbound.approval_id == question_id
        for entry in pending
    )


def _press(
    params: records.QuestionAnswerParams,
    question: records.Question,
    given: tuple[SavedProof | None, tuple[ChangedCall, ...]],
    now: str,
) -> Inbound:
    proof, changes = given
    # "I did not expect this" is a no that says so.
    unexpected = params.answer == "unexpected"
    answer: Literal["yes", "no"] = "yes" if params.answer == "yes" else "no"
    return Inbound(
        channel=MAC_CHANNEL,
        native_id=params.request_id,
        conversation=question.session,
        sender=MAC_SENDER,
        kind="approval_answer",
        text="",
        sent_at=now,
        received_at=now,
        approval_id=question.id,
        answer=answer,
        proof=proof,
        unexpected=unexpected,
        changes=changes,
    )


def _answer_saved(
    params: records.QuestionAnswerParams, question: records.Question, now: str
) -> NewEvent:
    # `press` is the event id the lane gives whatever it saves for the
    # press, so the fold knows which event ends the wait.
    payload: JsonObject = {
        "session": question.session,
        "approval_id": question.id,
        "answer": params.answer,
        "channel": MAC_CHANNEL,
        "press": inbound_event_id(MAC_CHANNEL, params.request_id),
    }
    return NewEvent(ANSWER_SAVED, READ_VERSION[ANSWER_SAVED], payload, now)


async def _taken_or_waited(
    context: LinkContext, session_id: str, question_id: str, press: str
) -> None:
    # Two waits in one bound: first until the feed has folded the saved
    # answer, so a fold from before it is not taken for the end of the
    # wait; then until the press is used, or the question closed.
    feed, clock = context.feed, context.clock
    started = clock.now()

    def closed(fold: SessionFold) -> bool:
        question = fold.question
        return question is None or question.id != question_id

    def seen(fold: SessionFold) -> bool:
        return closed(fold) or fold.waiting_press == press

    def used(fold: SessionFold) -> bool:
        return closed(fold) or fold.waiting_press != press

    if not await feed.wait_for(session_id, seen, _TAKEN_WITHIN):
        return
    left = _TAKEN_WITHIN - (clock.now() - started).total_seconds()
    if left > 0:
        await feed.wait_for(session_id, used, left)


async def _as_it_now_is(
    context: LinkContext, session_id: str, question_id: str
) -> JsonObject | None | Failure:
    # The question folded from its session's events at the head, open or
    # closed, with the proofs taken now.
    head = await context.log.head()
    if isinstance(head, Failure):
        return head
    parts = context.feed.parts
    read = await session_events(parts.log, parts.outside, session_id, head + 1)
    if isinstance(read, Failure):
        return read
    timeline = timeline_of(*read)
    question = next(
        (
            item
            for item in timeline.items
            if isinstance(item, records.Question) and item.id == question_id
        ),
        None,
    )
    if question is None:
        return None
    service = await parts.service_now()
    if isinstance(service, Failure):
        return service
    now = question_as_sent(question, now_of(service, (timeline.fold,)))
    return to_wire(records.QuestionAnswerReturns(question=now, at_pos=head))

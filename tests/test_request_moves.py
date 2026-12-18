"""A question in the view, bound to its call, and the move each state of it gives."""

import dataclasses
from typing import Any

import pytest

from lamplighter.core.day_tally import NONE_REACHED
from lamplighter.core.harness_texts import STOPPED_NOTICE
from lamplighter.core.next_move import (
    AnswerCall,
    DropTakenBack,
    EndRun,
    Expire,
    Move,
    RunCall,
    SaveAnswer,
    SetAside,
    Wait,
    next_move,
)
from lamplighter.core.run_view import RunView, view_of
from lamplighter.ports import Failure, InboxEntry
from tests.run_history import AT, SPEC, TOOLS, History, call, inbound, row, stop

# The question's end, half an hour after AT.
UNTIL = "2026-11-26T08:05:12.345Z"
JUST_AFTER = "2026-11-26T07:35:13.000Z"


def asked(history: History, reply_seq: int, **fields: Any) -> None:
    """Save a question for the first call of the reply at `reply_seq`."""
    payload = {
        "reply_seq": reply_seq,
        "call_index": 0,
        "call_id": "call_a",
        "approval_id": "ap-1",
        "action_hash": "a" * 64,
        "summary": "wait seconds=1",
        "expires_at": UNTIL,
        "rule_id": "ask_wait",
        "reason": "rule ask_wait",
        "code_reason": None,
        **fields,
    }
    history.add("approval_asked", payload)


def closed(history: History, kind: str, **fields: Any) -> None:
    history.add(kind, {"approval_id": "ap-1", **fields})


def waiting() -> History:
    """A run whose one call to `wait` has a question and nothing else."""
    history = History().start()
    reply = history.step_with(call("call_a"))
    asked(history, reply.seq)
    return history


def view(history: History) -> RunView:
    made = view_of(history.events)
    assert isinstance(made, RunView), made
    return made


def move(history: History, *rows: InboxEntry, now: str = AT) -> Move:
    return next_move(view(history), rows, SPEC, TOOLS, now, NONE_REACHED, frozenset())


def typed(native_id: str, text: str, at: str = JUST_AFTER) -> InboxEntry:
    made = dataclasses.replace(inbound(native_id, text), sent_at=at, received_at=at)
    return row(7, made)


def test_a_question_is_bound_to_its_call_and_counted_open() -> None:
    made = view(waiting())
    (open_call,) = made.open_calls
    assert open_call.request is not None
    assert open_call.request.approval_id == "ap-1"
    assert (open_call.request.answer, open_call.request.closed) == (None, False)
    assert made.open_requests == 1


@pytest.mark.parametrize(
    ("kind", "fields", "answer"),
    [
        ("approval_answered", {"answer": "yes", "answered_by": "you"}, "yes"),
        ("approval_answered", {"answer": "no", "answered_by": "you"}, "no"),
        ("approval_expired", {}, None),
        ("approval_superseded", {"by": "message"}, None),
    ],
)
def test_a_closing_event_closes_the_question_with_its_answer(
    kind: str, fields: dict[str, str], answer: str | None
) -> None:
    history = waiting()
    closed(history, kind, **fields)
    made = view(history)
    request = made.open_calls[0].request
    assert request is not None and (request.answer, request.closed) == (answer, True)
    assert made.open_requests == 0


def broken_logs() -> dict[str, History]:
    twice = waiting()
    closed(twice, "approval_expired")
    closed(twice, "approval_expired")
    unknown = waiting()
    closed(unknown, "approval_expired", approval_id="ap-2")
    asked_again = waiting()
    first_ask = asked_again.events[-1].payload["reply_seq"]
    assert isinstance(first_ask, int)
    asked(asked_again, first_ask, approval_id="ap-2")
    other_call = History().start()
    reply = other_call.step_with(call("call_a"))
    asked(other_call, reply.seq, call_id="call_b")
    bad_answer = waiting()
    closed(bad_answer, "approval_answered", answer="maybe", answered_by="you")
    return {
        "a question closed twice": twice,
        "a closing that names no question": unknown,
        "a second question for one call": asked_again,
        "a question that names another call at its place": other_call,
        "an answer that is neither yes nor no": bad_answer,
    }


@pytest.mark.parametrize("name", broken_logs())
def test_a_log_whose_questions_do_not_fit_is_broken(name: str) -> None:
    made = view_of(broken_logs()[name].events)
    assert isinstance(made, Failure) and made.kind == "fatal", made


def test_an_open_question_with_nothing_waiting_waits_until_its_end() -> None:
    history = waiting()
    made = move(history)
    assert made == Wait(view(history).open_calls[0], UNTIL)


def test_a_question_at_its_end_expires_though_a_yes_waits() -> None:
    history = waiting()
    assert isinstance(move(history, now=UNTIL), Expire)
    assert isinstance(move(history, typed("y1", "yes"), now=UNTIL), Expire)


def test_a_yes_saved_runs_the_call_with_its_question() -> None:
    history = waiting()
    closed(history, "approval_answered", answer="yes", answered_by="you")
    made = move(history)
    assert isinstance(made, RunCall) and made.approved is not None
    assert made.approved.approval_id == "ap-1"


def test_a_no_saved_answers_the_call_declined() -> None:
    history = waiting()
    closed(history, "approval_answered", answer="no", answered_by="you")
    made = move(history)
    assert isinstance(made, AnswerCall) and made.harness == "declined"


def test_a_yes_typed_after_the_question_is_saved_as_its_answer() -> None:
    entry = typed("y1", " YES\t")
    made = move(waiting(), entry)
    assert isinstance(made, SaveAnswer)
    assert (made.row, made.answer) == (entry, "yes")


@pytest.mark.parametrize(
    "entry",
    [
        typed("m2", "Something else."),
        typed("m2", "yes", at=AT.replace("07:35:12.345", "07:35:12.344")),
        typed("m2", "yes", at=UNTIL),
    ],
    ids=["another text", "a yes from before the question", "a yes at its end"],
)
def test_any_other_waiting_message_sets_the_question_aside(entry: InboxEntry) -> None:
    calls = view(waiting()).open_calls
    assert calls[0].request is not None
    assert move(waiting(), entry) == SetAside(calls, calls[0].request)


def test_a_stop_ends_the_run_before_the_question_is_looked_at() -> None:
    made = move(waiting(), row(7, stop("s1")), typed("y1", "yes"))
    assert made == EndRun("cancelled", "", "notice", STOPPED_NOTICE)


def test_a_yes_you_took_back_answers_nothing_and_is_used_up_first() -> None:
    taken = dataclasses.replace(typed("n2", "yes"), taken_back=True)
    assert move(waiting(), taken) == DropTakenBack((taken,), new_session=False)

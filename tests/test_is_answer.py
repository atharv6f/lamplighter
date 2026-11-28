"""What counts as an answer at the terminal, on made-up rows, at the edges of time."""

import dataclasses

import pytest

from lamplighter.core.next_move import is_answer
from lamplighter.core.run_view import Request
from lamplighter.ports import Inbound, InboxEntry, Sender

ASKED_AT = "2026-11-28T09:00:00.000Z"
EXPIRES_AT = "2026-11-28T09:30:00.000Z"
REQUEST = Request(
    payload={
        "reply_seq": 7,
        "call_index": 0,
        "call_id": "call_a",
        "approval_id": "a" * 16,
        "action_hash": "h" * 64,
        "summary": "shell asks for your yes",
        "expires_at": EXPIRES_AT,
        "rule_id": "no_rule",
        "reason": "no rule allows it",
    },
    at=ASKED_AT,
    seq=9,
    answer=None,
    closed=False,
)


def typed(text: str, at: str = "2026-11-28T09:01:00.000Z") -> InboxEntry:
    return InboxEntry(
        inbox_id=3,
        inbound=Inbound(
            channel="terminal",
            native_id="m9",
            conversation="sess-a",
            sender=Sender(id="local", verified=True),
            kind="message",
            text=text,
            sent_at=at,
            received_at=at,
        ),
    )


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        ("yes", "yes"),
        ("no", "no"),
        ("Yes", "yes"),
        ("YES", "yes"),
        ("nO", "no"),
        ("  yes\t", "yes"),
        ("\tno  ", "no"),
    ],
)
def test_yes_or_no_in_any_case_with_spaces_around_is_an_answer(
    text: str, answer: str
) -> None:
    assert is_answer(typed(text), REQUEST, 1) == answer


@pytest.mark.parametrize(
    "text",
    [
        "yes.",
        "y",
        "ok",
        "sure",
        "yes please",
        "no!",
        "ye s",
        "ye\u017f",
        "\uff59\uff45\uff53",
        "yes\u200b",
        "\u00a0yes",
        "",
    ],
)
def test_any_other_text_is_not_an_answer(text: str) -> None:
    assert is_answer(typed(text), REQUEST, 1) is None


def test_the_time_must_be_at_or_after_the_request_and_before_it_closes() -> None:
    assert is_answer(typed("yes", ASKED_AT), REQUEST, 1) == "yes"
    assert is_answer(typed("yes", "2026-11-28T08:59:59.999Z"), REQUEST, 1) is None
    assert is_answer(typed("yes", "2026-11-28T09:29:59.999Z"), REQUEST, 1) == "yes"
    assert is_answer(typed("yes", EXPIRES_AT), REQUEST, 1) is None
    assert is_answer(typed("yes", "2026-11-29T09:01:00.000Z"), REQUEST, 1) is None


def test_exactly_one_request_must_be_open() -> None:
    assert is_answer(typed("yes"), REQUEST, 0) is None
    assert is_answer(typed("yes"), REQUEST, 2) is None


def test_a_sender_who_is_not_verified_never_answers() -> None:
    row = typed("yes")
    stranger = dataclasses.replace(
        row.inbound, sender=Sender(id="someone", verified=False)
    )
    assert is_answer(InboxEntry(row.inbox_id, stranger), REQUEST, 1) is None


def test_a_stop_or_a_button_answer_is_not_a_typed_answer() -> None:
    row = typed("yes")
    command = dataclasses.replace(row.inbound, kind="command", command="stop")
    assert is_answer(InboxEntry(row.inbox_id, command), REQUEST, 1) is None

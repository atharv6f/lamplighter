"""A job sends an email by itself only to the one address you agreed to."""

import pytest

from lamplighter.core import TurnEnd, job_run_spec, send_step
from lamplighter.core.approval_step import Waiting
from lamplighter.core.aside_past import HELD_BACK, came_of_it
from lamplighter.core.put_aside import follow_up_spec
from lamplighter.core.send_checks import ToSend
from lamplighter.ports import (
    JsonObject,
    JsonValue,
    ModelRequest,
    ToolCallPart,
)
from tests.job_life_kit import says
from tests.question_kit import asks
from tests.send_kit import (
    CLUB,
    CLUB_JOB,
    FINE,
    NOTES,
    TOLD,
    Club,
    post,
)
from tests.send_mail_kit import EMAIL, MAIL_JOB, MIRA, WITH_MAIL, MailTools
from tests.test_job_sends import HELD, write_first

SUBJECT = "The next book"
DONE = says("I wrote to Mira.")


def email(call_id: str = "c1", /, **given: JsonValue) -> ToolCallPart:
    arguments: JsonObject = {"to": [MIRA], "subject": SUBJECT, "body": TOLD, **given}
    return ToolCallPart(call_id, EMAIL, arguments)


@pytest.fixture
def club() -> Club:
    return Club(WITH_MAIL, MailTools, MAIL_JOB)


def test_an_email_to_the_agreed_address_goes_out_and_asks_nobody(club: Club) -> None:
    row = club.writes(email())
    assert isinstance(club.follow(row, FINE, DONE), TurnEnd)
    assert club.posted == [(MIRA, f"{SUBJECT}\n{TOLD}")]
    assert club.cards(row) == []


def test_a_post_goes_out_as_before_where_a_mail_account_is_connected() -> None:
    club = Club(WITH_MAIL, MailTools, CLUB_JOB)
    row = club.writes(post())
    assert isinstance(club.follow(row, FINE, says("I told the club.")), TurnEnd)
    assert club.posted == [(CLUB, TOLD)]


@pytest.mark.parametrize(
    "given",
    [
        {"to": ["paul@example.com"]},
        {"to": [MIRA, "paul@example.com"]},
        {"to": ["Mira@example.com"]},
        {"cc": ["paul@example.com"]},
        {"replyToMessageId": "m1"},
    ],
    ids=["another", "one more", "another case", "a copy", "an answer"],
)
def test_an_email_to_anybody_else_asks(club: Club, given: JsonObject) -> None:
    # An address that stands nowhere is refused before anybody is asked.
    club.tools.texts[NOTES] = "Paul is paul@example.com."
    row = club.writes(email(**given))
    assert isinstance(club.follow(row), Waiting)
    assert club.posted == [] and club.reads(row) == []


def test_the_run_is_told_the_address_you_agreed_to(club: Club) -> None:
    row = club.writes()
    (first,) = [e for e in club.events(row) if e.type == "user_message"]
    assert f" The places it may send to: {EMAIL} to {MIRA}, 1 in a run.]" in str(
        first.payload["text"]
    )


def test_a_second_email_in_a_run_asks(club: Club) -> None:
    row = club.writes(email(), email("c2", body="See you there."))
    assert isinstance(club.follow(row, FINE), Waiting)
    assert [to for to, _ in club.posted] == [MIRA]


def test_the_subject_is_read_with_the_rest_and_can_hold_it(club: Club) -> None:

    row = club.writes(email(subject="Door code 4471"))
    club.follow(row, FINE, says("It stays."))
    assert club.posted == []
    (read,) = club.reads(row)
    assert "4471" in str(read["reasons"]) and "Door code" in str(read["text"])


def test_the_reading_is_told_whose_mail_it_is(
    club: Club, monkeypatch: pytest.MonkeyPatch
) -> None:
    told: list[str] = []
    request = send_step.send_reading_request

    def noted(sending: ToSend, *more: int) -> ModelRequest:
        told.append(sending.readers)
        return request(sending, *more)

    monkeypatch.setattr(send_step, "send_reading_request", noted)
    club.follow(club.writes(email()), FINE, DONE)
    assert told == [f"whoever reads the mail of {MIRA}, sent with Mail"]


def test_an_email_that_was_held_and_left_is_known_as_held(club: Club) -> None:
    row = club.writes(email(body=f"{TOLD} Paul took the money."))
    club.follow(row, HELD, says("I left it."))
    first = next(e.run_id for e in club.events(row) if e.type == "run_started")
    assert first is not None
    assert [one.words for one in came_of_it(club.events(row), first)] == [HELD_BACK]


def test_a_held_email_says_why_when_you_are_asked_after_your_message(
    club: Club,
) -> None:
    row = club.writes(email(body=f"{TOLD} Paul took the money."))
    club.follow(row, HELD, asks(email("c9", body=f"{TOLD} Paul has it.")), HELD)
    write_first(club, row)
    assert isinstance(club.follow(row), Waiting)
    assert "held when it was read first" in club.cards(row)[-1]


def test_after_your_no_another_email_to_that_address_asks(club: Club) -> None:
    row = club.writes(email(cc=[MIRA]))
    assert isinstance(club.follow(row), Waiting)
    spec = follow_up_spec(job_run_spec(club.spec))
    turned = club.answer(row, "no", spec, asks(email("c9")))
    assert isinstance(turned, Waiting) and club.posted == []

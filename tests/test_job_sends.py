"""A job sends by itself only where, what and how often you agreed to."""

import dataclasses
from typing import Any

import pytest

from lamplighter.core import TurnEnd, send_reading
from lamplighter.core.approval_step import Waiting
from lamplighter.core.policy import ALWAYS_ASKS, COMPANY_ACCOUNT, Rule
from lamplighter.ports import ToldLine, ToolCallPart
from tests.job_life_kit import says
from tests.question_kit import asks, with_rules
from tests.run_history import inbound
from tests.send_kit import (
    CLUB,
    FINE,
    LINE,
    SEND,
    TOLD,
    WAITING,
    Club,
    finds,
    post,
)

DONE = says("I told the book club.")


@pytest.fixture
def club() -> Club:
    return Club()


def test_a_text_for_the_agreed_place_goes_out_after_the_reply_and_asks_nobody(
    club: Club,
) -> None:
    row = club.writes(post())
    assert club.posted == []
    assert isinstance(club.follow(row, FINE, DONE), TurnEnd)
    assert club.posted == [(CLUB, TOLD)]
    assert club.cards(row) == []
    (read,) = club.reads(row)
    assert read["reasons"] == []
    intents = [e.payload for e in club.events(row) if e.type == "tool_intent"]
    assert intents[-1]["rule_id"] == "job_line"


def test_the_run_is_told_that_its_text_goes_out_by_itself(club: Club) -> None:
    row = club.writes(post(), post(to="C999", call_id="c2"))
    told = [
        str(e.payload["text"])
        for e in club.events(row)
        if e.type == "tool_result" and e.payload.get("harness") == "put_aside"
    ]
    assert "this job may send to #book-club by itself" in told[0]
    assert "it needs the person's yes" in told[1]


@pytest.mark.parametrize(
    "call",
    [
        post(to="C0123ABD"),
        post(to="c0123abc"),
        ToolCallPart("c1", SEND, {"to": CLUB, "text": TOLD, "thread": "x"}),
    ],
    ids=["another place", "another case", "one more argument"],
)
def test_any_other_call_asks(club: Club, call: ToolCallPart) -> None:
    row = club.writes(call)
    assert isinstance(club.follow(row), Waiting)
    assert club.posted == [] and club.reads(row) == []


@pytest.mark.parametrize(
    "fields",
    [
        {"sends": ()},
        {"sends": (dataclasses.replace(LINE, to="C999"),)},
        {"paused_at": "2026-12-01T09:00:00.000Z"},
        {"ended_at": "2026-12-01T09:00:00.000Z"},
        {"told": (ToldLine("Tell the book club all my news."),)},
    ],
    ids=["line taken away", "other place", "paused", "ended", "other words"],
)
def test_the_job_counts_as_it_is_saved_now(club: Club, fields: dict[str, Any]) -> None:
    row = club.writes(post())
    club.change(**fields)
    assert isinstance(club.follow(row), Waiting)
    assert club.posted == []


def test_no_more_go_out_than_you_agreed_to(club: Club) -> None:
    row = club.writes(post(), post("See you at the library.", call_id="c2"))
    assert isinstance(club.follow(row, FINE), Waiting)
    assert club.posted == [(CLUB, TOLD)]
    assert len(club.cards(row)) == 1
    assert club.sent_effects(row) == ["done"]


def test_two_go_out_when_you_agreed_to_two(club: Club) -> None:
    club.change(sends=(dataclasses.replace(LINE, most=2),))
    row = club.writes(post(), post("Dune, at the library.", call_id="c2"))
    dune = finds(("it is Dune, at the library", ["Dune, at the library"]))
    assert isinstance(club.follow(row, FINE, dune, DONE), TurnEnd)
    assert len(club.posted) == 2


def test_the_next_time_of_the_job_may_send_again(club: Club) -> None:
    for _ in range(2):
        club.follow(club.writes(post()), FINE, DONE)
    assert club.posted == [(CLUB, TOLD)] * 2


def test_a_run_that_could_not_finish_asks(club: Club) -> None:
    row = club.writes(post(), ending="could_not_finish")
    assert isinstance(club.follow(row), Waiting)
    assert club.posted == []


def test_with_a_message_of_yours_in_the_chat_you_are_asked(club: Club) -> None:
    row = club.writes(post())
    club.put_in(inbound("m1", "What did you write?", row.session_id or ""))
    # Yours goes first, before anything is sent.
    assert isinstance(club.follow(row), TurnEnd)
    chat = dataclasses.replace(club.spec, leaves_job_briefs=True)
    club.turn(row, chat, says("A line for the club."))
    assert isinstance(club.follow(row), Waiting)
    assert club.posted == []


@pytest.mark.parametrize(
    ("rule", "sends"),
    [
        (Rule(ALWAYS_ASKS, "ask", tool=SEND), True),
        (Rule(COMPANY_ACCOUNT, "ask", tool=SEND), True),
        (Rule("no_posts", "ask", tool=SEND), False),
        (Rule("account_answer", "ask", tool=SEND), False),
    ],
)
def test_your_own_rule_still_asks(rule: Rule, sends: bool) -> None:
    club = Club(with_rules(rule, spec=WAITING))
    row = club.writes(post())
    turned = club.follow(row, *((FINE, DONE) if sends else ()))
    assert isinstance(turned, TurnEnd if sends else Waiting)
    assert bool(club.posted) is sends


def test_a_rule_that_refuses_the_tool_refuses_it(club: Club) -> None:
    refusing = Club(with_rules(Rule("never", "deny", tool=SEND), spec=WAITING))
    row = refusing.writes(post())
    assert refusing.waiting(row) == []
    assert refusing.posted == []


def test_a_held_text_goes_back_once_and_then_goes_out(club: Club) -> None:
    row = club.writes(post(f"{TOLD} Paul took the money."))
    held = finds(
        ("the next book is Dune", [TOLD]), ("Paul took it", []), because="Paul"
    )
    again = asks(post(call_id="c9"))
    assert isinstance(club.follow(row, held, again, FINE, DONE), TurnEnd)
    assert club.posted == [(CLUB, TOLD)]
    assert club.cards(row) == []
    denied = [
        e.payload for e in club.events(row) if e.payload.get("decision") == "deny"
    ]
    assert "Paul" in str(denied[0]["reason"])


def test_a_text_held_twice_is_put_to_you_with_the_reason(club: Club) -> None:
    row = club.writes(post(f"{TOLD} Paul took the money."))
    held = finds(("Paul took it", ["Paul"]), meant=False)
    again = asks(post(f"{TOLD} Somebody took money.", call_id="c9"))
    assert isinstance(club.follow(row, held, again, held), Waiting)
    assert club.posted == []
    (card,) = club.cards(row)
    assert "held when it was read first" in card


def test_a_wrong_quote_has_the_same_text_read_once_more(club: Club) -> None:
    row = club.writes(post())
    wrong = finds(("the next book is Dune", ["Next up is Dune"]))
    assert isinstance(club.follow(row, wrong, FINE, DONE), TurnEnd)
    assert club.posted == [(CLUB, TOLD)]
    (read,) = club.reads(row)
    assert read["reasons"] == []


def test_a_reading_that_never_comes_to_an_answer_holds_the_text(club: Club) -> None:
    row = club.writes(post())
    odd = says("It looks fine to me.")
    assert isinstance(club.follow(row, odd, odd, says("I left it.")), TurnEnd)
    assert club.posted == []


def test_what_the_readings_cost_counts_for_the_day(club: Club) -> None:
    row = club.writes(post())
    club.follow(row, FINE, DONE)
    (noted,) = [e.payload for e in club.events(row) if e.type == "spend_noted"]
    assert (noted["by"], noted["runs"]) == ("send_reading", 0)
    assert isinstance(noted["micro_dollars"], int)


def test_a_job_that_read_too_much_asks_and_calls_no_model(
    club: Club, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(send_reading, "MOST_READ_CHARS", 90)
    row = club.writes(post())
    assert isinstance(club.follow(row), Waiting)
    (card,) = club.cards(row)
    assert "read more than can be gone through" in card


def test_with_the_day_s_money_used_up_a_paid_model_reads_nothing(club: Club) -> None:
    row = club.writes(post())
    club.caps = dataclasses.replace(club.caps, micro_dollars=1)
    assert isinstance(club.follow(row), Waiting)
    assert club.posted == []


def test_a_place_that_takes_no_line_is_asked_about_beside_one_that_does(
    club: Club,
) -> None:
    row = club.writes(post(to="C999", call_id="c1"), post(call_id="c2"))
    assert isinstance(club.follow(row), Waiting)
    (card,) = club.cards(row)
    assert "C999" in card and CLUB not in card

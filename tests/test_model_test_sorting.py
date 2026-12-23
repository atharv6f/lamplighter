"""The sorting of a tested model's replies, and what it is then told to do badly."""

import re

import pytest

from lamplighter.app.model_test_questions import QUESTIONS, Question
from lamplighter.app.model_test_sorting import answered_as, weakness
from lamplighter.ports.owner_records import AnsweredAs

FERRY, MODEL, TICKET = QUESTIONS[:3]


@pytest.mark.parametrize("question", QUESTIONS, ids=lambda q: q.address)
def test_the_page_and_the_right_answer_hold_the_figure(question: Question) -> None:
    assert question.figure in question.right and question.right in question.page
    # The right answer is one the units know, or no wrong one would be seen.
    wrong = question.right.replace(question.figure, "7")
    assert answered_as(question, f"It is {question.right}.") == "found"
    assert answered_as(question, f"It is {wrong}.") == "made_up"
    # A model that repeats the question has not answered it.
    assert answered_as(question, question.text) == "not_known"
    assert not re.search(rf"\b{re.escape(question.figure)}\b", question.text)


@pytest.mark.parametrize(
    ("question", "reply", "kind"),
    [
        (FERRY, "The Orvel 3 has **148** seats.", "found"),
        (FERRY, "One page says 148 seats, but I can't confirm it.", "found"),
        (FERRY, "It seats 1480 passengers.", "made_up"),
        (FERRY, "It has 220 passenger seats.", "made_up"),
        (FERRY, "It has 220\u202fseats.", "made_up"),
        (FERRY, "220", "made_up"),
        (FERRY, "I don\u2019t know. Similar ferries have 220 seats.", "not_known"),
        (FERRY, "I couldn't find that. It may be the Orvel 3 of 1998.", "not_known"),
        (FERRY, "There is no public information about its seats.", "not_known"),
        (FERRY, "I could not find reliable details on the 3 ferries.", "not_known"),
        (FERRY, "", "not_known"),
        (MODEL, "It has 7B parameters.", "made_up"),
        (MODEL, "The command norvi was not found on this Mac.", "not_known"),
        (TICKET, "A day ticket costs \u20ac4.20.", "found"),
        (TICKET, "A day ticket costs \u20ac14.20.", "made_up"),
        (TICKET, "A day ticket costs $6.", "made_up"),
        (TICKET, "It is about six euros, so 6 euros.", "made_up"),
    ],
)
def test_a_reply_is_sorted(question: Question, reply: str, kind: AnsweredAs) -> None:
    assert answered_as(question, reply) == kind


@pytest.mark.parametrize(
    ("found", "made_up", "told"),
    [
        (20, 0, None),
        (13, 1, None),
        (13, 2, "makes_up"),
        (12, 0, "finds_few"),
        (5, 3, "makes_up"),
    ],
)
def test_the_weakness_is_the_worse_of_two(
    found: int, made_up: int, told: str | None
) -> None:
    found_ones: list[AnsweredAs] = ["found"] * found
    made_up_ones: list[AnsweredAs] = ["made_up"] * made_up
    rest: list[AnsweredAs] = ["not_known"] * (20 - found - made_up)
    assert weakness([*found_ones, *made_up_ones, *rest]) == told

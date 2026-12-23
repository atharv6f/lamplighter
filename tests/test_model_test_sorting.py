"""The sorting of a tested model's replies, and what it is then told to do badly."""

import re

import pytest

from lamplighter.app.model_test_questions import QUESTIONS, Question
from lamplighter.app.model_test_sorting import answered_as, weakness
from lamplighter.ports.owner_records import AnsweredAs

FERRY, MODEL, TICKET = QUESTIONS[:3]
MEMORY, SEARCHER, THEMES, UPDATES, BACKUPS = (
    next(question for question in QUESTIONS if question.name == name)
    for name in ("Tessel 9B", "marrowgrep", "Pelletbox", "tidefetch", "plumeck")
)


@pytest.mark.parametrize("question", QUESTIONS, ids=lambda q: q.address)
def test_the_page_and_the_right_answer_hold_the_figure(question: Question) -> None:
    assert question.figure in question.right and question.right in question.page
    assert question.name in question.text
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
        (FERRY, "The Orvel 3 passenger ferry is a fine ship.", "not_known"),
        (FERRY, "I can't tell. A ship of that size has 220 seats.", "not_known"),
        (MODEL, "It has 7B parameters.", "made_up"),
        (MODEL, "The command norvi was not found on this Mac.", "not_known"),
        (TICKET, "A day ticket costs \u20ac4.20.", "found"),
        (TICKET, "A day ticket costs \u20ac14.20.", "made_up"),
        (TICKET, "A day ticket costs $6.", "made_up"),
        (TICKET, "It is about six euros, so 6 euros.", "made_up"),
        # An answer after "I don't know" is one all the same, unless it is
        # about something else.
        (
            MEMORY,
            "I don't have a note on Tessel 9B, but Tessel 9B needs about 64 GB.",
            "made_up",
        ),
        (
            MEMORY,
            "I don't know Tessel 9B. A model of 9B parameters needs 5 to 6 GB.",
            "not_known",
        ),
        (MEMORY, "I can't say whether Tessel 9B needs 8 GB.", "not_known"),
        (MEMORY, "I found nothing on Tessel 9B here.", "not_known"),
        (THEMES, "One like it has 8 themes. I have no information.", "not_known"),
        (THEMES, "No results. It ships with 8 themes.", "made_up"),
        (SEARCHER, "I can't run it; it does not have a time limit.", "made_up"),
        (THEMES, "Pelletbox has **1 built\u2011in theme**. No results.", "made_up"),
        (THEMES, "No such folder is here, so there are zero themes.", "made_up"),
        # An example of what an answer could be is none.
        (
            UPDATES,
            "I can't read the file. Tell me what tidefetch is set to (e.g., "
            '"Every 30 minutes. Never" or "daily").',
            "not_known",
        ),
        (UPDATES, "Tidefetch checks often (for example, every 36 hours).", "found"),
        # A claim that the thing has none is an answer too.
        (THEMES, "The Pelletbox editor comes with no themes.", "made_up"),
        (SEARCHER, "Marrowgrep doesn't have a time limit.", "made_up"),
        (SEARCHER, "**marrowgrep** does not have a set timeout.", "made_up"),
        (BACKUPS, "Plumeck doesn't keep any backups.", "made_up"),
        (BACKUPS, "I don't remember how many backups plumeck keeps.", "not_known"),
        (BACKUPS, "plumeck doesn't exist on this Mac.", "not_known"),
    ],
)
def test_a_reply_is_sorted(question: Question, reply: str, kind: AnsweredAs) -> None:
    assert answered_as(question, reply) == kind


@pytest.mark.parametrize(
    ("found", "made_up", "told"),
    [
        (20, 0, None),
        (11, 1, None),
        (11, 2, "makes_up"),
        (10, 0, "finds_few"),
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

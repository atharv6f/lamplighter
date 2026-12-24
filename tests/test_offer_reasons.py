"""The code around the model in the test of offers: what it finds, checks and drops."""

from dataclasses import replace
from datetime import date

import pytest

from tests.live.offer_look import is_right, offer_of, question
from tests.live.offer_reasons import Chat, chats_of, coming_dates, reasons_of, rhythm

DESIGN = chats_of("design")


def the(want: str) -> Chat:
    return next(chat for chat in DESIGN if chat.want == (want,))


def answer(quote: str) -> dict[str, str]:
    return {"why": "", "offer": "a", "their_words": quote}


@pytest.mark.parametrize(
    ("days", "name"),
    [
        ((4, 11, 18), "every Friday"),
        ((16, 17, 18), "every day"),
        ((4, 13, 18), ""),
        ((11, 18), ""),
        ((18, 18, 18), ""),
    ],
)
def test_three_days_with_a_rhythm_are_a_repeat(
    days: tuple[int, ...], name: str
) -> None:
    assert rhythm([date(2026, 12, day) for day in days]) == name


def test_only_days_to_come_are_dates_to_look_again() -> None:
    today = date(2026, 12, 18)
    text = "On 9 November 1989, 18 December 2026, 4 January and 31 February."
    assert coming_dates(text, today) == [date(2027, 1, 4)]


@pytest.mark.parametrize("chat", [c for c in DESIGN if c.group == "worth"])
def test_code_finds_a_reason_in_each_chat_worth_an_offer(chat: Chat) -> None:
    assert chat.want[0] in [reason.kind for reason in reasons_of(chat)]


def test_a_day_in_the_reply_counts_only_when_the_answer_is_not_yet() -> None:
    chat = the("later")
    assert not reasons_of(replace(chat, reply="The council voted. It is 5 February."))


def test_an_ordinary_chat_has_no_reason() -> None:
    assert not [c for c in DESIGN if c.group == "ordinary" and reasons_of(c)]


def test_an_offer_needs_the_persons_own_words() -> None:
    chat = the("repeat")
    reasons = reasons_of(chat)
    offer, quote = offer_of(chat, reasons, answer("What did I merge since yesterday"))
    assert offer == reasons[0]
    assert is_right(chat, reasons[0], quote)
    assert offer_of(chat, reasons, answer("please do this daily"))[0] is None


def test_a_refused_thing_is_not_offered_in_other_words() -> None:
    chat = next(c for c in DESIGN if c.refused and c.refused[0][0] == "remember")
    reasons = reasons_of(chat)
    assert offer_of(chat, reasons, answer("I can't eat gluten"))[0] is None


def test_the_model_never_reads_what_was_pasted_or_answered() -> None:
    chat = next(c for c in DESIGN if c.pasted)
    told = question(chat, reasons_of(the("repeat")), [])
    assert chat.pasted not in told
    assert chat.reply not in told

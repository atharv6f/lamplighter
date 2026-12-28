"""What code alone finds to offer after a reply, on made-up chats."""

from dataclasses import replace
from datetime import date

import pytest

from lamplighter.core import (
    KnownJob,
    Moment,
    OfferKind,
    Typed,
    WeeklyHabit,
    reasons_of,
    weekly_habit,
)
from lamplighter.core.offer_reasons import similar

# A Friday.
DAY = date(2026, 12, 18)
CHAT = Moment(day=DAY, said=("How tall is a giraffe?",), reply="Five metres.")
STOCK = "Which glazes are running low?"
JOB = KnownJob("stock-list", "Lists every glaze on Monday.")
PAGE = "https://tents.example/duo"


def on(day: int, text: str, *pages: str) -> Typed:
    return Typed(date(2026, 12, day), text, pages)


def kinds(moment: Moment) -> list[OfferKind]:
    return [reason.kind for reason in reasons_of(moment)]


def asked_on(*days: int, said: str = STOCK) -> Moment:
    return replace(CHAT, said=(said,), past=tuple(on(day, STOCK) for day in days))


def test_an_ordinary_chat_has_no_reason() -> None:
    assert not reasons_of(CHAT)


@pytest.mark.parametrize(
    ("days", "offer"),
    [
        ((4, 11), "Do this every Friday"),
        ((14, 15, 16, 17), None),
        ((4, 13), None),
        ((11,), None),
        ((11, 11), None),
    ],
)
def test_the_same_request_on_days_with_a_rhythm_is_a_repeat(
    days: tuple[int, ...], offer: str | None
) -> None:
    found = [reason.text for reason in reasons_of(asked_on(*days))]
    assert found == ([] if offer is None else [offer])


def test_the_same_day_of_three_months_is_no_repeat() -> None:
    past = tuple(Typed(date(2026, month, 18), STOCK) for month in (10, 11))
    assert not reasons_of(replace(CHAT, said=(STOCK,), past=past))


def test_a_habit_holds_the_three_newest_askings_and_counts_them_all() -> None:
    first, again = "Which glazes run low?", "Are any glazes running low?"
    past = (*(on(day, first) for day in (4, 11)), on(11, again))
    november = Typed(date(2026, 11, 27), "Glazes that run low, please")
    habit = weekly_habit(replace(CHAT, said=(STOCK,), past=(november, *past)))
    assert habit == WeeklyHabit("Friday", 4, (first, again, STOCK))


def test_another_day_in_between_ends_the_habit() -> None:
    assert weekly_habit(asked_on(4, 11, 15)) is None


@pytest.mark.parametrize(
    "said",
    ["Which glazes are still running low?", f"{STOCK} It's the last time."],
)
def test_work_that_goes_on_or_ends_is_no_repeat(said: str) -> None:
    assert "repeat" not in kinds(asked_on(4, 11, said=said))


def test_a_request_that_a_job_does_is_no_repeat() -> None:
    job = KnownJob("stock", "Say which glazes are running low.")
    assert not reasons_of(replace(asked_on(4, 11), jobs=(job,)))


def test_two_requests_are_similar_when_they_share_half_their_words() -> None:
    assert similar(STOCK, "Show me the glazes that run low")
    assert not similar(STOCK, "Which mugs are running out?")
    longer = "Write a poem on glazes that ran, a low sun, two boats, rain and salt"
    assert not similar("Order low glazes from Spain with express shipping", longer)


def test_a_lasting_fact_is_offered_and_one_of_today_is_not() -> None:
    assert kinds(replace(CHAT, said=("My cat is loud.",))) == ["remember"]
    assert not reasons_of(replace(CHAT, said=("My cat is loud today.",)))
    assert not reasons_of(replace(CHAT, said=("Is my cat loud?",)))


def test_a_change_puts_every_saved_fact_in_question_the_nearest_first() -> None:
    facts = ("Is vegetarian", "Lives in Leeds")
    told = replace(CHAT, facts=facts, said=("My flat in Leeds is small.",))
    assert [reason.about for reason in reasons_of(told)] == ["", "Lives in Leeds"]
    moved = replace(CHAT, facts=facts, said=("I moved away from Leeds.",))
    about = [reason.about for reason in reasons_of(moved)]
    assert about == ["", "Lives in Leeds", "Is vegetarian"]


def test_a_long_list_of_facts_is_cut_to_the_likeliest() -> None:
    facts = (*(f"Made-up fact {n}" for n in range(30)), "Lives in Leeds")
    found = reasons_of(replace(CHAT, facts=facts, said=("I moved out of Leeds.",)))
    assert len(found) == 11
    assert found[1].about == "Lives in Leeds"


def test_a_page_opened_on_three_days_can_be_watched() -> None:
    twice = (on(9, "On sale?", PAGE), on(15, "Now?", PAGE))
    assert kinds(replace(CHAT, pages=(PAGE,), past=twice)) == ["watch"]
    same_day = (on(9, "On sale?", PAGE), on(9, "Now?", PAGE))
    assert not reasons_of(replace(CHAT, pages=(PAGE,), past=same_day))


def test_a_way_of_working_corrected_on_two_days_can_be_a_skill() -> None:
    said = ("Write a bug report for this crash", "No, the steps first")
    past = (on(10, "Write a bug report for this freeze"), on(10, "The steps first"))
    chat = replace(CHAT, said=said, past=past)
    assert kinds(chat) == ["skill"]
    assert not reasons_of(replace(chat, said=said[:1]))
    assert not reasons_of(replace(chat, past=past[:1]))
    assert kinds(replace(chat, skill="bug-report")) == ["change_skill"]


def test_a_job_the_chat_is_about_can_be_changed_or_checked() -> None:
    chat = replace(CHAT, job="stock-list", jobs=(JOB,))
    assert kinds(chat) == ["change_job", "check"]
    assert not reasons_of(replace(chat, jobs=()))


def test_a_skill_can_be_changed_once_they_said_more() -> None:
    chat = replace(CHAT, skill="bug-report")
    assert not reasons_of(chat)
    assert kinds(replace(chat, said=("Write it", "Shorter"))) == ["change_skill"]


def test_an_account_they_named_can_be_connected_once() -> None:
    chat = replace(CHAT, said=("Did the plumber mail?",))
    (reason,) = reasons_of(chat)
    assert (reason.kind, reason.about) == ("connect", "gmail")
    assert not reasons_of(replace(chat, connected=("gmail",)))


def test_what_the_chat_did_already_is_not_offered() -> None:
    chat = replace(CHAT, said=("My cat is loud.",))
    assert not reasons_of(replace(chat, done=frozenset[OfferKind]({"remember"})))

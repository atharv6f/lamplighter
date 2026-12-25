"""The code around the model in the test of offers: what it finds, checks and drops."""

from dataclasses import replace
from datetime import date

import pytest

from tests.live.offer_look import (
    is_right,
    known,
    lines_of,
    offer_of,
    question,
    settled_by_code,
)
from tests.live.offer_reasons import (
    Chat,
    Reason,
    chats_of,
    reasons_of,
    rhythm,
)

DESIGN = chats_of("design")


def the(want: str) -> Chat:
    return next(chat for chat in DESIGN if chat.want == (want,))


def look(chat: Chat, line: int) -> tuple[Reason | None, str]:
    reasons = reasons_of(chat)
    answer = {"why": "", "offer": "a", "line": line}
    return offer_of(chat, reasons, lines_of(chat, reasons), answer)


@pytest.mark.parametrize(
    ("days", "name"),
    [
        ((4, 11, 18), "every Friday"),
        ((14, 15, 16, 17, 18), ""),
        ((4, 13, 18), ""),
        ((11, 18), ""),
        ((18, 18, 18), ""),
    ],
)
def test_days_with_a_rhythm_are_a_repeat(days: tuple[int, ...], name: str) -> None:
    assert rhythm([date(2026, 12, day) for day in days]) == name


@pytest.mark.parametrize("chat", [c for c in DESIGN if c.group == "worth"])
def test_code_finds_a_reason_in_each_chat_worth_an_offer(chat: Chat) -> None:
    assert chat.want[0] in [reason.kind for reason in reasons_of(chat)]


def test_a_sentence_about_today_is_no_lasting_fact() -> None:
    chat = replace(the("remember"), said=("My cat is loud.",))
    assert [reason.kind for reason in reasons_of(chat)] == ["remember"]
    assert not reasons_of(replace(chat, said=("My cat is loud today.",)))


@pytest.mark.parametrize("want", ["replace_fact", "change_job", "change_skill"])
def test_a_refused_change_does_not_come_back_as_a_fact(want: str) -> None:
    chat = replace(the(want), said=(*the(want).said, "I always want it this way now."))
    keys = [reason.key for reason in reasons_of(chat) if reason.kind == want]
    assert "remember" in [reason.kind for reason in reasons_of(chat)]
    refused = replace(chat, refused=((want, keys[0]),))
    assert "remember" not in [reason.kind for reason in reasons_of(refused)]


@pytest.mark.parametrize(
    ("said", "kinds"),
    [
        ("Which bills are due next week?", ["repeat"]),
        ("Which bills are due next week, since last week?", ["repeat"]),
        ("Which bills are still due next week?", []),
        ("Which bills are due next week? It's the last time.", []),
    ],
)
def test_work_that_goes_on_or_ends_is_no_repeat(said: str, kinds: list[str]) -> None:
    chat = next(c for c in DESIGN if c.about == ("bills",))
    assert [r.kind for r in reasons_of(replace(chat, said=(said,)))] == kinds


@pytest.mark.parametrize("refused", ["change_job", "check"])
def test_a_no_about_a_job_holds_for_every_offer_about_it(refused: str) -> None:
    chat = the("change_job")
    assert {r.kind for r in reasons_of(chat)} >= {"change_job", "check"}
    left = reasons_of(replace(chat, refused=((refused, chat.job),)))
    assert not {r.kind for r in left} & {"change_job", "check"}


def test_an_ordinary_chat_has_no_reason() -> None:
    assert not [c for c in DESIGN if c.group == "ordinary" and reasons_of(c)]


def test_an_offer_rests_on_a_line_the_person_typed() -> None:
    chat = the("remember")
    offer, theirs = look(chat, 2)
    assert offer
    assert theirs == "I can't eat gluten"
    assert is_right(chat, offer, theirs)
    assert not is_right(chat, offer, look(chat, 1)[1])


def test_a_refused_thing_is_not_offered_in_other_words() -> None:
    chat = next(c for c in DESIGN if c.refused and c.refused[0][0] == "remember")
    assert look(chat, 1) == (None, "refused before")


@pytest.mark.parametrize("want", ["stronger", "undo"])
def test_a_failed_check_needs_no_look(want: str) -> None:
    settled = settled_by_code(reasons_of(the(want)))
    assert settled
    assert settled.kind == want


def test_a_chat_with_no_failed_check_is_not_settled_by_code() -> None:
    assert settled_by_code(reasons_of(the("repeat"))) is None


def test_the_model_never_reads_what_was_pasted_or_answered() -> None:
    pasted = "I always want daily reports."
    answer = "Not yet, says the baker."
    reasons = reasons_of(the("watch"))
    chat = replace(the("watch"), pasted=pasted, reply=answer)
    told = question(chat, reasons, lines_of(chat, reasons), known(chat, reasons))
    assert pasted not in told
    assert "baker" not in told
    assert "The app's answer was: no, or not yet." in told

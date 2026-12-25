"""What a look shows a model of a made-up chat, and which of its answers count."""

from dataclasses import replace
from datetime import date

import pytest

from lamplighter.adapters import ScriptedBreak, ScriptedReply
from lamplighter.core import (
    CHOOSE_OFFER,
    Chosen,
    KnownJob,
    Look,
    Moment,
    Reason,
    Typed,
    fold_reply,
    look_at,
    look_request,
    read_look,
    reasons_of,
)
from lamplighter.core.harness_texts import OFFER_CONDITIONS, OFFER_LOOK_SYSTEM
from lamplighter.core.offer_look import MOST_LINES
from lamplighter.ports import Failure, JsonObject, TextPart, ToolCallPart
from tests.check_draft_kit import USAGE, played
from tests.offer_log import choosing

DAY = date(2026, 12, 18)
PAGE = "https://tents.example/duo"
FACT = Moment(
    day=DAY,
    said=("Find a cake.\nI can't eat gluten",),
    reply="Try the almond one.",
    facts=("Likes cake",),
)
WATCH = Moment(
    day=DAY,
    said=("Is the tent on sale?",),
    reply="Not yet, says the shopkeeper.",
    pages=(PAGE,),
    past=(
        Typed(date(2026, 12, 9), "Is the tent on sale?", (PAGE,)),
        Typed(date(2026, 12, 9), "What rhymes with tent?"),
        Typed(date(2026, 12, 15), "And now?", (PAGE,)),
    ),
)


def look_of(moment: Moment) -> Look:
    return look_at(moment, reasons_of(moment))


def told(moment: Moment) -> str:
    (message,) = look_request(look_of(moment)).messages
    (part,) = message.parts
    assert isinstance(part, TextPart)
    return part.text


def read(moment: Moment, reply: ScriptedReply | ScriptedBreak) -> object:
    return read_look(look_of(moment), fold_reply(played(reply)))


def test_the_model_reads_their_lines_what_the_app_knows_and_the_offers() -> None:
    assert told(WATCH) == (
        "Today is Friday 18 December 2026.\n\n"
        "They typed in this chat:\n"
        "1. Is the tent on sale?\n\n"
        "They typed in earlier chats:\n"
        "2. (Wednesday 9 December) Is the tent on sale?\n"
        "3. (Tuesday 15 December) And now?\n\n"
        "The app knows:\n"
        "- The app's answer was: no, or not yet.\n\n"
        "Offers:\n"
        f"a. Tell them when {PAGE} changes ({OFFER_CONDITIONS['watch']})\n"
        "nothing"
    )


def test_a_look_is_one_call_with_one_tool_and_the_fixed_words() -> None:
    request = look_request(look_of(FACT))
    assert request.system == (OFFER_LOOK_SYSTEM,)
    assert [tool.name for tool in request.tools] == [CHOOSE_OFFER]
    assert (request.max_output, request.retries) == (1_500, 0)
    assert request.reasoning_allowed


def test_the_model_never_reads_the_reply_and_is_told_of_a_pasted_text() -> None:
    assert "shopkeeper" not in told(WATCH)
    assert "The app knows" not in told(replace(WATCH, reply="Yes, since today."))
    assert "(They also pasted a text, left out here.)" not in told(WATCH)
    pasted = replace(WATCH, pasted=True)
    assert "(They also pasted a text, left out here.)" in told(pasted)


def test_the_model_is_told_the_job_the_skill_and_the_missing_account() -> None:
    chat = Moment(
        day=DAY,
        said=("Any mail for me?", "Shorter"),
        reply="I can't look.",
        job="sums",
        skill="plain-words",
        jobs=(KnownJob("sums", "Adds up the rows."),),
    )
    text = told(chat)
    assert (
        "- This chat is about a result of their job 'sums: Adds up the rows.'." in text
    )
    assert "- The answer was made with their skill 'plain-words'." in text
    assert "- Their gmail isn't connected, so the app could not look there." in text


def test_an_offer_rests_on_a_line_the_person_typed() -> None:
    chosen = read(FACT, choosing("a", line=2))
    assert isinstance(chosen, Chosen)
    assert chosen.reason.kind == "remember"
    assert chosen.line.text == "I can't eat gluten"


def test_nothing_is_an_answer() -> None:
    assert read(FACT, choosing("nothing")) is None


@pytest.mark.parametrize(
    "arguments",
    [
        None,
        {"why": "", "offer": "a"},
        {"why": "", "offer": "z", "line": 1},
        {"why": "", "offer": "a", "line": 0},
        {"why": "", "offer": "a", "line": 3},
    ],
)
def test_a_choice_that_is_not_on_the_list_is_no_choice(
    arguments: JsonObject | None,
) -> None:
    call = ToolCallPart(id="c", name=CHOOSE_OFFER, arguments=arguments)
    found = read(FACT, ScriptedReply((call,), "tool_calls", USAGE))
    assert isinstance(found, Failure)
    assert (found.kind, found.source) == ("invalid_input", "offer_look")


def test_a_reply_with_no_call_says_where_it_stopped() -> None:
    found = read(FACT, ScriptedReply((TextPart("Let me see"),), "max_output", USAGE))
    assert isinstance(found, Failure)
    assert found.message == (
        "The look gave no choice: it stopped at max_output with 0 calls."
    )


def test_a_failed_call_gives_its_own_failure() -> None:
    down = Failure(kind="unavailable", effect="none", message="Down.", source="model")
    assert read(FACT, ScriptedBreak((), down)) == down


def test_a_reply_says_not_yet_in_its_first_sentence_only() -> None:
    late = replace(WATCH, reply="Yes, since today. You do not need a code.")
    assert "The app knows" not in told(late)


def test_a_repeat_shows_the_same_requests_and_no_other_of_that_day() -> None:
    stock = "Which glazes are running low?"
    friday = date(2026, 12, 11)
    past = (
        Typed(date(2026, 12, 4), stock),
        Typed(friday, stock),
        Typed(friday, "What rhymes with glaze?"),
    )
    chat = Moment(day=DAY, said=(stock,), reply="Ochre.", past=past)
    assert [line.text for line in look_of(chat).lines] == [stock] * 3
    corrected = replace(chat, said=(stock, "No, by colour"))
    skill = Reason("skill", "Save it", stock)
    lines = look_at(corrected, (skill,)).lines
    assert lines[-1].text == "What rhymes with glaze?"


def test_many_earlier_requests_show_only_the_newest() -> None:
    past = tuple(
        Typed(date(2026, 11, day), WATCH.said[0], (PAGE,)) for day in range(1, 30)
    )
    lines = look_of(replace(WATCH, past=past)).lines
    assert len(lines) == 1 + MOST_LINES
    assert lines[-1].day == date(2026, 11, 29)


def test_a_long_day_shows_only_its_newest_lines() -> None:
    said = (*(f"Line {n}." for n in range(40)), "My cat is loud.")
    lines = look_of(replace(FACT, said=said)).lines
    assert len(lines) == MOST_LINES
    assert lines[-1].text == "My cat is loud."

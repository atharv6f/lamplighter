"""Your words show that you want to be told later, or name only what to watch."""

from pathlib import Path

import pytest

from lamplighter.app.check_setting_up import ASK_FIRST, ASK_NOW, SET_UP_CHECK
from lamplighter.core import asking_run_spec
from lamplighter.core.asking import ASK_YOU
from lamplighter.core.harness_texts import NOBODY_WOULD_TELL, sent_back
from lamplighter.core.wish_to_be_told import asks_to_be_told, names_only_a_source
from lamplighter.ports import Event, JsonObject
from tests.check_desk import LEASE, CheckDesk, calls
from tests.question_kit import DONE, of_type
from tests.run_history import SPEC
from tests.test_sent_back import says

RAIN = "Let me know if it's going to rain on Saturday for the fair."
BANK = "Watch my savings account."
NOW = ASK_NOW.format(wish=BANK)
QUESTION: JsonObject = {
    "question": "What should reach you?",
    "answers": ["Every payment", "Payments over $200"],
    "after_the_answer": "you_do_it",
}


@pytest.fixture
def desk(tmp_path: Path) -> CheckDesk:
    return CheckDesk(tmp_path, asking_run_spec(SPEC))


def sent(desk: CheckDesk) -> list[Event]:
    return list(of_type(desk.events, "reply_sent_back"))


@pytest.mark.parametrize(
    "wish",
    [
        RAIN,
        BANK,
        "please keep an eye on the ferry page",
        "If the plumber writes, tell me",
        "I'm away from Friday. If the plumber writes, tell me.",
        "Tell me about anything urgent while I\u2019m away",
        "From now on, tell me what the club writes",
        "Tell me every evening what came in",
    ],
)
def test_a_wish_to_be_told_later_is_seen(wish: str) -> None:
    assert asks_to_be_told(wish)


@pytest.mark.parametrize(
    "wish",
    [
        "",
        "Do I have a note on tea?",
        "Tell me about the ferry",
        "What should I watch tonight?",
        "Write to the plumber if the tap still drips",
    ],
)
def test_other_words_are_no_such_wish(wish: str) -> None:
    assert not asks_to_be_told(wish)


@pytest.mark.parametrize(
    ("wish", "bare"),
    [
        (BANK, True),
        ("Keep an eye on my aunt's emails", True),
        ("From now on, watch the club's page", True),
        ("Tell me when people answer my ad for the boat", True),
        ("Let me know if someone replies", True),
        ("Tell me when people answer my ad for the boat with over $900", False),
        ("Tell me when Lena answers my ad for the boat", False),
        ("Watch my savings account for fees", False),
        ("Watch my savings account and tell me if it drops below $50", False),
        ("Tell me about anything urgent", False),
        ("Tell me when the parcel is there", False),
        (f"Watch my inbox. {'It is a busy one. ' * 4}", False),
    ],
)
def test_only_a_source_is_named_or_more(wish: str, bare: bool) -> None:
    assert names_only_a_source(wish) is bare


def test_a_reply_goes_back_when_nothing_would_tell_you(desk: CheckDesk) -> None:
    desk.write(RAIN, says("It looks dry."), calls(SET_UP_CHECK, LEASE))
    (back,) = sent(desk)
    assert back.payload["note"] == sent_back((NOBODY_WOULD_TELL,))
    desk.write("yes", DONE)
    assert len(sent(desk)) == 1 and len(desk.checks) == 1


def test_it_goes_back_once_and_then_stands(desk: CheckDesk) -> None:
    desk.write(RAIN, says("It looks dry."), says("I can only look now."))
    (reply,) = of_type(desk.events, "reply_ready")
    assert reply.payload["text"] == "I can only look now." and len(sent(desk)) == 1


def test_a_reply_that_asks_you_or_answers_about_now_is_sent(desk: CheckDesk) -> None:
    desk.write(RAIN, says("In which town is it?"))
    desk.write("How do I cook rice?", says("In twice as much water."))
    assert sent(desk) == []


def test_your_no_to_the_check_is_the_end_of_it(desk: CheckDesk) -> None:
    desk.write(RAIN, calls(SET_UP_CHECK, LEASE))
    desk.write("no", says("Then nothing is set up."))
    assert sent(desk) == [] and desk.checks == ()


def test_an_answer_still_belongs_to_the_wish_before_it(desk: CheckDesk) -> None:
    desk.write(RAIN, calls(ASK_YOU, QUESTION))
    desk.write("Every payment", says("Noted."), says("I can't look there."))
    assert len(sent(desk)) == 1


def test_only_a_chat_that_can_set_up_a_check_sends_it_back(desk: CheckDesk) -> None:
    desk.without_checks()
    desk.write(RAIN, says("It looks dry."))
    assert sent(desk) == []


def test_a_bare_source_is_turned_back_until_you_were_asked(desk: CheckDesk) -> None:
    desk.write(BANK, calls(SET_UP_CHECK, LEASE), calls(ASK_YOU, QUESTION))
    assert desk.told[:2] == [ASK_FIRST, NOW] and desk.questions == []
    desk.write("Payments over $200", calls(SET_UP_CHECK, LEASE))
    assert len(desk.questions) == 1


def test_a_bare_source_is_set_up_all_the_same_when_sent_again(desk: CheckDesk) -> None:
    desk.write(BANK, calls(SET_UP_CHECK, LEASE), calls(SET_UP_CHECK, LEASE, "c2"))
    assert desk.told == [ASK_FIRST, NOW] and len(desk.questions) == 1

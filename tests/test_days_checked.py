"""A day that looks wrong is put right before others see it, and before you read it."""

import asyncio
from collections.abc import Sequence
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.core import harness_texts
from lamplighter.core.harness_texts import WRONG_DAY_AGAIN, sent_back, wrong_day_said
from lamplighter.core.heard import heard_in
from lamplighter.core.run_view import view_of
from lamplighter.ports import Event, Failure, TextPart, ToolCallPart
from tests.question_kit import Scene, asks, of_type, put, results, scene_of
from tests.run_history import SPEC, History, inbound

# The kit's clock starts on Thursday 26 November 2026. 16 July 2027 is a Friday.
ASKED = "Move lunch with Tom to 16 July 2027, and tell him."


def post(text: str, call_id: str = "p1") -> ToolCallPart:
    return ToolCallPart(call_id, "post", {"to": "tom", "text": text})


def says(text: str) -> ScriptedReply:
    return ScriptedReply((TextPart(text),), "end")


def ran(scene: Scene, said: str = ASKED) -> tuple[Event, ...]:
    async def scenario() -> tuple[Event, ...]:
        try:
            await scene.say(inbound("n1", said))
            await scene.turn(SPEC)
            return await scene.events()
        finally:
            scene.close()

    return asyncio.run(scenario())


def notes_of(events: Sequence[Event]) -> list[object]:
    return [event.payload["note"] for event in of_type(events, "reply_sent_back")]


# A change that others will see.


@pytest.mark.parametrize(
    ("text", "why"),
    [
        (
            "Lunch is on Thursday 16 July 2027.",
            "Thursday 16 July 2027 is a Friday. Put the day right.",
        ),
        ("Lunch is on Monday now.", "Monday is in nothing the user said"),
        (
            "Lunch is today, 27 November.",
            "Today is Thursday 26 November. Put the day right.",
        ),
    ],
)
def test_a_message_with_a_wrong_day_is_refused_before_you_are_asked(
    text: str, why: str
) -> None:
    events = ran(scene_of(asks(post(text)), says("I couldn't tell him.")))
    (result,) = results(events)
    assert (result["harness"], result["rule_id"]) == ("denied", "wrong_day")
    assert why in str(result["text"])
    assert of_type(events, "approval_asked") == []


def test_the_same_message_sent_again_goes_on() -> None:
    wrong = "Lunch is on Monday now."
    events = ran(scene_of(asks(post(wrong)), asks(post(wrong, "p2"))))
    assert [each["rule_id"] for each in results(events)[:1]] == ["wrong_day"]
    (asked,) = of_type(events, "approval_asked")
    assert asked.payload["call_id"] == "p2"


def test_a_wrong_day_in_another_message_is_refused_too() -> None:
    two = asks(post("Lunch is on Monday."), post("Lunch is on Sunday.", "p2"))
    events = ran(scene_of(two, says("Told nobody.")))
    assert [each["rule_id"] for each in results(events)] == ["wrong_day"] * 2


@pytest.mark.parametrize(
    "text",
    [
        "Lunch is on Friday 16 July 2027.",
        "Lunch is on Friday.",
        # Today and tomorrow.
        "Can you talk on Thursday, or Friday?",
    ],
)
def test_a_message_with_the_right_day_goes_on_to_you(text: str) -> None:
    events = ran(scene_of(asks(post(text))))
    assert len(of_type(events, "approval_asked")) == 1


def test_a_change_only_you_see_is_not_held_up() -> None:
    events = ran(scene_of(asks(put("plan", "Lunch on Monday.")), says("Saved.")))
    assert WRONG_DAY_AGAIN not in str(results(events))


@pytest.mark.parametrize(
    ("text", "held"),
    [("Lunch, Thursday 16 July 2027.", True), ("Lunch on Monday.", False)],
)
def test_a_change_only_you_see_off_this_mac_is_held_for_a_date_alone(
    text: str, held: bool
) -> None:
    # Nobody is asked before it, so a day the calendar says is wrong goes back.
    scene = scene_of(asks(post(text)), says("Saved."))
    scene.tools.unseen = {"post"}
    events = ran(scene)
    assert (WRONG_DAY_AGAIN in str(results(events))) is held


# The closing words.


def test_a_date_with_another_days_name_goes_back_once() -> None:
    wrong = says("Your flight is on Thursday 16 July 2027.")
    events = ran(scene_of(wrong, wrong), "When do I fly?")
    why = "Thursday 16 July 2027 is a Friday."
    assert notes_of(events) == [sent_back((wrong_day_said(why),))]


def test_a_day_from_nowhere_counts_only_after_a_change() -> None:
    known = says("Boxing Day is a Sunday this time.")
    assert notes_of(ran(scene_of(known), "Tell me of Boxing Day.")) == []
    saved = asks(put("plan", "Lunch."))
    events = ran(scene_of(saved, says("Saved for Monday."), says("Saved.")))
    (note,) = notes_of(events)
    assert "Monday is in nothing the user said" in str(note)


def test_the_day_of_the_one_change_must_be_the_one_named() -> None:
    said = "It was on Tuesday. Move it to 16 July 2027."
    saved = asks(put("lunch", "2027-07-16T13:00"))
    events = ran(scene_of(saved, says("Moved to Tuesday."), says("Moved.")), said)
    why = "The change you made is on Friday."
    assert notes_of(events) == [sent_back((wrong_day_said(why),))]
    right = says("Moved from Tuesday to Friday.")
    assert notes_of(ran(scene_of(saved, right), said)) == []


def test_two_dated_changes_say_nothing_of_a_day() -> None:
    said = "Lunch is on 16 July 2027, tea on 20 July 2027, both after Monday."
    saved = asks(put("lunch", "2027-07-16"), put("tea", "2027-07-20", "c2"))
    assert notes_of(ran(scene_of(saved, says("Not on Monday.")), said)) == []


# What a day is held against.


def test_the_day_is_the_one_where_you_are() -> None:
    history = History().start("Hello.")
    view = view_of(history.events)
    assert not isinstance(view, Failure)
    late = datetime(2026, 11, 26, 23, 0, tzinfo=UTC)
    there = heard_in(history.events, view, SPEC, late, ZoneInfo("Asia/Tokyo"))
    assert there.today == date(2026, 11, 27)
    assert heard_in(history.events, view, SPEC, late, None).today == date(2026, 11, 26)
    assert there.newest == "Hello."
    assert "Hello." in there.texts


def test_the_refusal_says_how_to_go_on() -> None:
    assert harness_texts.wrong_day("post", "Why.") == (
        "post was not run: Why. Make the call again with the right day. If the day"
        " is right as it is, send the same call again."
    )

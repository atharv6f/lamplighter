"""A reminder's day must fit the words that say when, or it is refused once."""

import asyncio
from datetime import date

import pytest

from lamplighter.adapters import FakeReminders, ReminderTool, ScriptedReply
from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.core.asking_checks import Heard
from lamplighter.core.reminder_checks import NO_WORDS, wrong_moment
from lamplighter.ports import JsonObject, ToolCallPart
from tests.question_kit import Scene, asks, results, scene_of
from tests.run_history import SPEC, inbound

# A Sunday.
TODAY = date(2026, 12, 27)
SAID = (
    "Remind me to call the dentist tomorrow at half past 12.",
    "The survey closes on Friday 8 January. It’s next Tuesday or never.",
)


def wrong(day: str | None, words: str) -> str | None:
    arguments: JsonObject = {"title": "x", "day": day, "their_words_for_when": words}
    return wrong_moment(arguments, Heard(SAID[0], SAID, TODAY))


@pytest.mark.parametrize(
    ("day", "words"),
    [
        ("2026-12-28", "tomorrow at half past 12"),
        ("2026-12-28", "Tomorrow at  half past 12."),
        ("2027-01-08", "Friday 8 January"),
        ("2026-12-29", "it's next Tuesday"),
        ("2027-01-05", "next Tuesday"),
        (None, ""),
        ("soon", "soon"),
    ],
)
def test_a_day_that_fits_the_words_goes_on(day: str | None, words: str) -> None:
    assert wrong(day, words) is None


@pytest.mark.parametrize(
    ("day", "words", "why"),
    [
        ("2026-12-28", "", NO_WORDS),
        ("2026-12-28", "in the morning", "is in nothing the user said"),
        ("2026-12-29", "tomorrow", "tomorrow is Monday 28 December."),
        ("2027-01-07", "Friday 8 January", "Thursday 7 January is not a Friday."),
        ("2026-12-30", "next Tuesday", "Wednesday 30 December is not a Tuesday."),
    ],
)
def test_a_day_that_does_not_fit_is_named(day: str, words: str, why: str) -> None:
    assert why in str(wrong(day, words))


def reminds(day: str, call_id: str) -> ScriptedReply:
    arguments: JsonObject = {
        "title": "Call the dentist",
        "day": day,
        "their_words_for_when": "tomorrow",
    }
    return asks(ToolCallPart(call_id, "set_reminder", arguments))


def ran(*replies: ScriptedReply) -> tuple[list[JsonObject], list[str | None]]:
    # The kit's clock starts on Thursday 26 November 2026.
    lists = FakeReminders()
    scene: Scene = scene_of(*replies)
    loop = scene.loop
    tool = ReminderTool(lists, False, lambda: "UTC", loop.clock, CountingIds("r"))
    loop.tools = tool

    async def scenario() -> list[JsonObject]:
        try:
            await scene.say(inbound("n1", "Remind me to call the dentist tomorrow."))
            await scene.turn(SPEC)
            return results(await scene.events())
        finally:
            scene.close()

    return asyncio.run(scenario()), [r.day for r in lists.held.values()]


def test_a_wrong_day_is_refused_once_and_the_right_one_is_set() -> None:
    told, days = ran(reminds("2026-11-28", "c1"), reminds("2026-11-27", "c2"))
    assert (told[0]["harness"], told[0]["rule_id"]) == ("denied", "wrong_moment")
    assert days == ["2026-11-27"]


def test_the_same_day_given_again_is_set() -> None:
    _, days = ran(reminds("2026-11-28", "c1"), reminds("2026-11-28", "c2"))
    assert days == ["2026-11-28"]

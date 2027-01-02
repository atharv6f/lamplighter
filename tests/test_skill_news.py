"""The skills a chat is told of: its first list stays, and a message brings the news."""

import asyncio
import dataclasses
from collections.abc import Sequence

from lamplighter.core import (
    Front,
    RunSpec,
    TurnEnd,
    front_texts,
    run_turn,
    session_front,
    skills_index,
)
from lamplighter.core.harness_texts import skills_changed
from lamplighter.core.prompt_front import SkillEntry
from lamplighter.core.run_view import view_of
from lamplighter.core.shared_words import words_of
from lamplighter.core.skill_news import (
    SkillNews,
    listed_skills,
    news_for,
    skills_told,
)
from lamplighter.core.user_message import shown_text
from lamplighter.ports import Event, Failure, ModelRequest, TextPart, to_plain
from tests.loop_kit import Loop
from tests.run_history import SESSION, SPEC, History, inbound
from tests.test_memory_snapshot import MEMORY, Recorder, answer, loop_with

TRIPS = SkillEntry("trip-plans", "Plans a made-up trip.")
NOTES = SkillEntry("meeting-notes", "Writes up a made-up meeting.")
NAMES = SkillEntry("invoice-names", "Names a made-up invoice.")
NEWER_NOTES = SkillEntry("meeting-notes", "Writes up a made-up meeting in one line.")


def spec_with(*skills: SkillEntry) -> RunSpec:
    """Give a run's settings with these skills in its front."""
    texts = front_texts("A made-up prompt.", None, skills)
    return dataclasses.replace(SPEC, memory=MEMORY, system_texts=texts, skills=skills)


async def said(
    loop: Loop, native_id: str, *skills: SkillEntry, replaces: str | None = None
) -> tuple[Event, ...]:
    """Send one message while these are the skills, and give the session's events."""
    message = dataclasses.replace(inbound(native_id, "Hello."), replaces=replaces)
    await loop.inbox.accept(message)
    ended = await run_turn(SESSION, spec_with(*skills), loop.deps)
    assert isinstance(ended, TurnEnd) and ended.reason == "done", ended
    return await loop.events(SESSION)


def last_message(request: ModelRequest) -> str:
    part = request.messages[-1].parts[0]
    assert isinstance(part, TextPart)
    return part.text


def news_of(events: Sequence[Event]) -> list[object]:
    return [e.payload.get("skill_news") for e in events if e.type == "user_message"]


def requests_of(*lists: tuple[SkillEntry, ...]) -> list[ModelRequest]:
    """Give the requests of a chat with one message for each list of skills."""
    recorder = Recorder(*(answer() for _ in lists))

    async def scene() -> None:
        loop = await loop_with(recorder)
        for number, skills in enumerate(lists):
            await said(loop, f"m{number}", *skills)

    asyncio.run(scene())
    return recorder.requests


def test_a_new_skill_leaves_the_front_of_a_chat_that_is_going_as_it_was() -> None:
    first, second, third = requests_of((TRIPS,), (TRIPS, NOTES), (TRIPS, NOTES))
    assert second.system == first.system == third.system
    # The earlier messages are sent as they were, so all of it is read once.
    assert second.messages[: len(first.messages)] == first.messages
    assert third.messages[: len(second.messages)] == second.messages
    news = skills_changed(["meeting-notes: Writes up a made-up meeting."], [])
    assert news in last_message(second)
    assert "meeting-notes" not in last_message(third)


def test_the_first_skill_of_all_is_told_in_the_same_way() -> None:
    first, second = requests_of((), (NOTES,))
    assert second.system == first.system
    assert "meeting-notes" in last_message(second)


def test_a_skill_taken_out_and_one_described_anew_are_told_once() -> None:
    _, second, third, fourth = requests_of(
        (TRIPS, NOTES), (NEWER_NOTES,), (NEWER_NOTES,), (TRIPS, NEWER_NOTES)
    )
    line = "meeting-notes: Writes up a made-up meeting in one line."
    assert skills_changed([line], ["trip-plans"]) in last_message(second)
    assert "skills have changed" not in last_message(third)
    back = skills_changed(["trip-plans: Plans a made-up trip."], [])
    assert back in last_message(fourth)


def test_a_new_chat_has_every_skill_in_its_front_and_is_told_no_news() -> None:
    (only,) = requests_of((TRIPS, NOTES))
    assert only.system[2] == skills_index((TRIPS, NOTES))
    assert "skills have changed" not in last_message(only)


def test_a_message_that_replaces_the_one_with_the_news_brings_it_again() -> None:
    recorder = Recorder(answer(), answer(), answer(), answer())

    async def scene() -> tuple[Event, ...]:
        loop = await loop_with(recorder)
        await said(loop, "m1", TRIPS)
        events = await said(loop, "m2", TRIPS, NOTES)
        replaced = [e.event_id for e in events if e.type == "user_message"][-1]
        await said(loop, "m3", TRIPS, NOTES, replaces=replaced)
        return await said(loop, "m4", TRIPS, NOTES)

    events = asyncio.run(scene())
    news = {
        "now": [{"name": NOTES.name, "description": NOTES.description}],
        "gone": [],
    }
    assert news_of(events) == [None, news, news, None]


def told_history() -> History:
    """Give a chat that began with one skill and was told of a second."""
    history = History()
    history.add("session_started", {"channel": "terminal", "conversation": "s"})
    listed = {"text": "", "kept_here": False, "skills": listed_skills([TRIPS])}
    history.add("memory_snapshot", listed)
    history.start("Hello.").step_with(TextPart("Hello."), reason="end")
    history.start("And now?", "m2", "run-2")
    told = history.events[-1]
    news = to_plain(SkillNews((NOTES,), ()))
    payload = {**told.payload, "skill_news": news}
    history.events[-1] = dataclasses.replace(told, payload=payload)
    return history


def test_a_summary_takes_the_news_below_its_cut_into_the_front() -> None:
    front = Front((), spec_with(NOTES, NAMES).system_texts)
    history = told_history()
    told = history.events[-1].seq
    assert session_front(front, history.events).system == spec_with(TRIPS).system_texts
    # A summary of what came before the news leaves the front as it was.
    history.summarized(told)
    assert session_front(front, history.events).system == spec_with(TRIPS).system_texts
    history.summarized(told + 1)
    both = spec_with(TRIPS, NOTES).system_texts
    assert session_front(front, history.events).system == both
    # What the front took in is known, so only the rest is news.
    known = skills_told(history.events)
    assert news_for(known, (TRIPS, NOTES), False, 99) is None
    now = news_for(known, (NOTES, NAMES), False, 99)
    assert now == SkillNews((NAMES,), ("trip-plans",))


def test_a_chat_that_saved_no_list_is_told_nothing() -> None:
    history = History().start("Hello.")
    assert news_for(skills_told(history.events), (NOTES,), False, 99) is None


def test_the_news_stands_over_the_message_and_not_in_its_words() -> None:
    message = told_history().events[-1].payload
    assert message["text"] == "And now?"
    assert shown_text(message).index("meeting-notes") < shown_text(message).index("And")


def test_the_words_of_a_skill_are_never_taken_for_words_you_typed() -> None:
    # Neither is in the run's own system texts: both were taken out since.
    events = told_history().events
    view = view_of(events)
    assert not isinstance(view, Failure)
    words = words_of(events, view, spec_with())
    assert any("made-up trip" in text for text in words.private)
    assert any("made-up meeting" in text for text in words.private)
    assert not any("made-up" in text for text in words.shared)

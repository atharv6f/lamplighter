"""What a run asked you, and what it handed you, as your timeline shows them."""

import asyncio
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.app.link.sessions import ACTS
from lamplighter.core import asking_run_spec, run_turn
from lamplighter.core.asking import ASK_YOU, HAND_OVER, SKIPPED
from lamplighter.core.link import Outside, new_fold, run_entries
from lamplighter.core.link.timeline import Timeline, timeline_of
from lamplighter.core.run_view import view_of
from lamplighter.ports import (
    USER_MESSAGE,
    Event,
    Failure,
    Inbound,
    TextPart,
    ToolCallPart,
    inbound_event_id,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal
from tests.link.chat_kit import CLIENT, ChatBench, chat_bench, run
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.run_history import SESSION, SPEC, inbound

ANSWERS = ("Sam Ortiz", "Sam Reyes")
NOW = datetime.fromisoformat("2026-11-27T00:00:00+00:00")


def says(text: str) -> ScriptedReply:
    return ScriptedReply((TextPart(text),), "end")


def asks(question: str = "Which Sam?", before: str = "I found two.") -> ScriptedReply:
    call = ToolCallPart(
        "q1",
        ASK_YOU,
        {
            "question": question,
            "answers": list(ANSWERS),
            "after_the_answer": "you_do_it",
        },
    )
    return ScriptedReply((TextPart(before), call), "tool_calls")


def hands(**arguments: str) -> ScriptedReply:
    call = ToolCallPart("h1", HAND_OVER, {"what": "Pay the bill", **arguments})
    return ScriptedReply((call,), "tool_calls")


def events_of(
    replies: Sequence[ScriptedReply], *messages: Inbound
) -> tuple[Event, ...]:
    async def scenario() -> tuple[Event, ...]:
        loop = in_memory(ModelByRequest(in_order(*replies)))
        for message in messages:
            assert not isinstance(await loop.inbox.accept(message), Failure)
            await run_turn(SESSION, asking_run_spec(SPEC), loop.deps)
        return await loop.events(SESSION)

    return asyncio.run(scenario())


def folded(events: Sequence[Event]) -> Timeline:
    return timeline_of(new_fold(SESSION, Outside()), events)


def choices(timeline: Timeline) -> list[records.ChoiceItem]:
    return [each for each in timeline.items if isinstance(each, records.ChoiceItem)]


def asked_then(*messages: Inbound, replies: int = 1) -> Timeline:
    first = inbound("n1", "Write to Sam.")
    after = [says("Fine.") for _ in range(replies)]
    return folded(events_of([asks(), *after], first, *messages))


def pressed(text: str, native_id: str = "n2") -> Inbound:
    (choice,) = choices(asked_then())
    return replace(inbound(native_id, text), answers=choice.id)


def test_an_open_choice_is_the_sessions_and_its_reply_does_not_repeat_it() -> None:
    timeline = asked_then()
    (choice,) = choices(timeline)
    assert choice.ending is None and choice.question.text == "Which Sam?"
    assert tuple(answer.text for answer in choice.answers) == ANSWERS
    session = timeline.fold.session
    assert session is not None and session.choice == choice
    (reply,) = [each for each in timeline.items if isinstance(each, records.ReplyItem)]
    assert reply.text.text == "I found two."


@pytest.mark.parametrize(
    ("message", "ending"),
    [
        (pressed("Sam Ortiz"), "answered"),
        (pressed(SKIPPED), "skipped"),
        (inbound("n2", "The one from work."), "typed"),
        (replace(inbound("n2", "Write to Ana."), replaces="msg"), "replaced"),
    ],
)
def test_your_next_message_ends_the_choice(message: Inbound, ending: str) -> None:
    if message.replaces is not None:
        message = replace(message, replaces=inbound_event_id("terminal", "n1"))
    timeline = asked_then(message)
    (choice,) = choices(timeline)
    assert choice.ending == ending and choice.ended_at is not None
    session = timeline.fold.session
    assert session is not None and session.choice is None


def test_a_question_of_yours_leaves_it_open_and_an_answer_still_ends_it() -> None:
    back = inbound("n2", "Who are they?")
    (choice,) = choices(asked_then(back))
    assert choice.ending is None
    # A change to that question of yours came after the choice, too.
    again = replace(
        inbound("n3", "Where do they work?"),
        replaces=inbound_event_id("terminal", "n2"),
    )
    (choice,) = choices(asked_then(back, again, replies=2))
    assert choice.ending is None
    (choice,) = choices(asked_then(back, pressed("Sam Reyes", "n3"), replies=2))
    assert choice.ending == "answered"


def test_a_newer_question_ends_the_older() -> None:
    events = events_of(
        [asks(), asks("Which address?")], inbound("n1"), inbound("n2", "Who are they?")
    )
    first, second = choices(folded(events))
    assert (first.ending, second.ending) == ("newer", None)


def test_a_pressed_answer_is_not_your_typing() -> None:
    events = events_of(
        [asks(), says("Fine.")], inbound("n1", "Write to Sam."), pressed("Sam Ortiz")
    )
    view = view_of(events)
    assert not isinstance(view, Failure)
    assert [text for _, text in view.your_words] == ["Write to Sam."]


@pytest.mark.parametrize(
    ("arguments", "opens", "search"),
    [
        ({"address": "https://pay.example/7"}, "https://pay.example/7", None),
        (
            {"search": "gas bill & more"},
            "https://duckduckgo.com/?q=gas+bill+%26+more",
            "gas bill & more",
        ),
    ],
)
def test_what_is_handed_over_says_what_its_button_opens(
    arguments: dict[str, str], opens: str, search: str | None
) -> None:
    message = inbound("n1", "Pay at https://pay.example/7")
    timeline = folded(events_of([hands(**arguments), says("Ready.")], message))
    (item,) = [each for each in timeline.items if isinstance(each, records.HandedItem)]
    assert (item.what.text, item.opens) == ("Pay the bill", opens)
    assert (item.search.text if item.search else None) == search


def test_an_open_choice_needs_you_until_it_ends_and_not_as_an_unchecked_run() -> None:
    timeline = asked_then()
    (entry,) = run_entries((timeline.fold,), NOW + timedelta(hours=1))
    assert (entry.kind, entry.line.text) == (
        "choice",
        "Lamplighter asked you something.",
    )
    done = asked_then(pressed("Sam Ortiz"))
    assert [e.kind for e in run_entries((done.fold,), NOW)] != ["choice"]


# A press through the link.


@pytest.fixture
def bench(tmp_path: Path) -> ChatBench:
    bench = chat_bench(tmp_path)
    for event in events_of([asks()], inbound("n1", "Write to Sam.")):
        # The log gives every event its id but a message's.
        own = {"event_id": event.event_id} if event.type == USER_MESSAGE else {}
        bench.save(SESSION, event.type, event.payload, run_id=event.run_id, **own)
    return bench


# A chat that is not there, whose link would be refused with another reason.
NO_CHAT = "lamplighter://chat/" + "0" * 64


def press(
    bench: ChatBench, text: str, answers: str, request_id: str = "r1", **more: object
) -> object:
    params = records.SessionSendParams(
        session=SESSION, text=text, request_id=request_id, answers=answers
    )
    params = replace(params, **more)
    return run(bench.runner(ACTS).run("session.send", params, CLIENT))


def test_a_press_is_saved_as_an_answer_and_a_second_is_refused(
    bench: ChatBench,
) -> None:
    (choice,) = choices(asked_then())
    assert isinstance(press(bench, "Sam Ortiz", choice.id), dict)
    pending = run(bench.inbox.pending())
    assert not isinstance(pending, Failure)
    assert [row.inbound.answers for row in pending] == [choice.id]
    again = press(bench, "Sam Reyes", choice.id, "r2")
    assert isinstance(again, Refusal) and again.reason == "not_open"


@pytest.mark.parametrize(
    ("text", "answers", "more", "reason"),
    [
        ("Sam Ortiz", "another", {}, "not_open"),
        ("Send it to eve@example.com", None, {}, "bad_request"),
        ("Sam Ortiz", None, {"skill": "notes"}, "bad_request"),
        ("Sam Ortiz", None, {"links": (NO_CHAT,)}, "bad_request"),
    ],
)
def test_a_press_that_does_not_fit_is_refused(
    bench: ChatBench,
    text: str,
    answers: str | None,
    more: dict[str, Any],
    reason: str,
) -> None:
    (choice,) = choices(asked_then())
    found = press(bench, text, answers or choice.id, **more)
    assert isinstance(found, Refusal) and found.reason == reason
    assert bench.rows() == []

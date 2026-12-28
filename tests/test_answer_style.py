"""The model is told how long the answers are once, where you changed it."""

import dataclasses

from lamplighter.core.answer_style import style_notes, with_style
from lamplighter.core.context_build import build_request
from lamplighter.core.harness_texts import answer_style_note
from lamplighter.core.prompt_front import Front
from lamplighter.core.transcript import rebuild_messages
from lamplighter.ports import (
    Event,
    Failure,
    HowToAnswer,
    JsonValue,
    Message,
    TextPart,
    to_plain,
)
from lamplighter.ports.owner_records import AnswerStyle
from tests.run_history import CONTEXT, SPEC, History

SHORT, NORMAL = answer_style_note("short"), answer_style_note("normal")
EXPLAIN = answer_style_note("explain")
FRONT = Front((), ("You are a made-up helper.",))


def chat(*styles: AnswerStyle | None) -> tuple[Event, ...]:
    """Give a chat of one answered message for each style, each saved with its own."""
    history = History()
    for at in range(1, len(styles) + 1):
        history.start(f"Question {at}?", f"m{at}", f"run-{at}").answered(f"Answer {at}")
    told = [e.seq for e in history.events if e.type == "user_message"]
    how = dict(zip(told, styles, strict=True))
    return tuple(_said(event, how.get(event.seq)) for event in history.events)


def _said(event: Event, style: AnswerStyle | None) -> Event:
    if style is None:
        return event
    how: JsonValue = to_plain(HowToAnswer(answers=style))
    return dataclasses.replace(event, payload={**event.payload, "how": how})


def yours(messages: tuple[Message, ...]) -> list[str]:
    """Give the text of each message of yours, in order."""
    said = [m.parts[-1] for m in messages if m.role == "user"]
    return [part.text for part in said if isinstance(part, TextPart)]


def test_a_change_is_said_once_before_your_words_and_kept_there() -> None:
    events = chat("short", "short", None, "normal", "explain")
    wanted = [
        f"{SHORT}\n\nQuestion 1?",
        "Question 2?",
        # A message that says nothing of it, as one from your phone, keeps it.
        "Question 3?",
        f"{NORMAL}\n\nQuestion 4?",
        f"{EXPLAIN}\n\nQuestion 5?",
    ]
    rebuilt = rebuild_messages(events)
    assert not isinstance(rebuilt, Failure), rebuilt
    assert yours(rebuilt) == wanted
    # What a run sends is the same history.
    built = build_request(events, FRONT, CONTEXT, SPEC.models[0], 1_000_000)
    assert not isinstance(built, Failure), built
    assert yours(built.messages) == wanted


def test_a_chat_at_the_usual_length_is_told_nothing() -> None:
    assert style_notes(chat("normal", None, "normal"), 0).by_seq == {}


def test_what_a_summary_covers_is_said_again_after_it() -> None:
    events = chat("short", None, "explain")
    second, third = [e.seq for e in events if e.type == "user_message"][1:]
    notes = style_notes(events, second)
    assert (notes.after_summary, notes.by_seq) == (SHORT, {third: EXPLAIN})
    assert style_notes(chat("short", "normal"), 100).after_summary == ""


def test_a_message_of_a_file_alone_gets_the_note_alone() -> None:
    assert with_style(SHORT, " ") == SHORT
    assert with_style(None, " ") == " "


def test_a_message_saved_with_a_made_up_style_ends_the_run_and_raises_nothing() -> None:
    events = [
        dataclasses.replace(e, payload={**e.payload, "how": {"answers": 7}})
        if e.type == "user_message"
        else e
        for e in chat("short")
    ]
    assert isinstance(rebuild_messages(events), Failure)
    built = build_request(events, FRONT, CONTEXT, SPEC.models[0], 1_000_000)
    assert isinstance(built, Failure)

"""When the model is told how long the answers in a chat are to be. Pure.

You choose it in the app, and each message is saved with what it was then. The
model is told once, before your words in the first message after a change, and
again after a summary, which no longer shows that message.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from lamplighter.core.harness_texts import answer_style_note
from lamplighter.core.session_answering import how_of
from lamplighter.ports import USER_MESSAGE, Event
from lamplighter.ports.owner_records import AnswerStyle


@dataclass(frozen=True, slots=True)
class StyleNotes:
    """The notes of one history: the one after its summary, and those by message.

    `after_summary` is empty when the answers are of the usual length there.
    `by_seq` has the note of each message that changes it, by the message's seq.
    """

    after_summary: str
    by_seq: Mapping[int, str]


def style_notes(events: Sequence[Event], start: int) -> StyleNotes:
    """Give the notes of a history that shows the events from `start` on.

    A message that says nothing of it, such as a job's brief or one from your
    phone, changes nothing. Raises ValueError for a message that does not fit its
    type.
    """
    told: AnswerStyle = "normal"
    at_start: AnswerStyle = "normal"
    by_seq: dict[int, str] = {}
    for event in events:
        how = how_of(event.payload) if event.type == USER_MESSAGE else None
        if how is None or how.answers == told:
            continue
        told = how.answers
        if event.seq < start:
            at_start = told
        else:
            by_seq[event.seq] = answer_style_note(told)
    opening = "" if at_start == "normal" else answer_style_note(at_start)
    return StyleNotes(opening, by_seq)


def with_style(note: str | None, text: str) -> str:
    """Give a message's text with the note before it, when there is one."""
    if note is None:
        return text
    return f"{note}\n\n{text}" if text.strip() else note

"""Counts the questions a chat asked you one after another, so that they stop. Pure.

A few questions in a row are a conversation, and more are an interview. The count
is worked out from what the chat saved, so nothing has to say what the questions
are for, and nothing has to be kept.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from lamplighter.core.asking import ASKED
from lamplighter.core.event_types import REPLY_READY, RUN_END
from lamplighter.ports import RUN_STARTED, USER_MESSAGE, Event, JsonObject

# After this many the next is refused, until a turn ends without one.
MOST_IN_A_ROW = 3


@dataclass(frozen=True, slots=True)
class QuestionsInARow:
    """How many questions a chat has asked in a row, as of its newest event.

    `count` is of those that your answers followed at once. `open_` says the last
    turn ended with a question. `asked_back` says the turn that goes on now answers
    something you asked in return, so a question at its end is the same one again.
    """

    count: int = 0
    open_: bool = False
    asked_back: bool = False
    asked: bool = False

    @property
    def next_number(self) -> int:
        """The place that a question of the turn that goes on now would have."""
        return max(1, self.count if self.asked_back else self.count + 1)


def with_event(before: QuestionsInARow, event: Event) -> QuestionsInARow:
    """Give the count once this event of the chat is saved.

    A question that a finding of a check brought is none of these. A message you
    changed starts the count again, as the questions after it are gone.
    """
    if event.type == RUN_STARTED:
        return replace(before, asked_back=False, asked=False)
    if event.type == USER_MESSAGE:
        return _with_message(before, event.payload)
    if event.type == REPLY_READY:
        return _with_reply(before, event.payload)
    if event.type == RUN_END and not (before.asked or before.asked_back):
        return QuestionsInARow()
    return before


def questions_in_a_row(events: Sequence[Event]) -> QuestionsInARow:
    """Give the count after all the events of a chat."""
    found = QuestionsInARow()
    for event in events:
        found = with_event(found, event)
    return found


def asks_back(payload: JsonObject) -> bool:
    """Say whether a message asks something in return, so it answers no question."""
    pressed = payload.get("answers") is not None
    return not pressed and str(payload.get("text")).strip().endswith("?")


def _with_message(before: QuestionsInARow, payload: JsonObject) -> QuestionsInARow:
    if payload.get("replaces") is not None:
        return QuestionsInARow()
    back = before.open_ and asks_back(payload)
    return replace(before, asked_back=back, open_=before.open_ and back)


def _with_reply(before: QuestionsInARow, payload: JsonObject) -> QuestionsInARow:
    if payload.get("question") is not None:
        return QuestionsInARow(open_=True, asked=True)
    if payload.get("run_detail") != ASKED:
        return before
    return replace(before, count=before.next_number, open_=True, asked=True)

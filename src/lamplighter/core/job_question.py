"""The question a job's run asked you, and whether it still waits for an answer. Pure.

A job's run ends whether you answer or not, so its question is saved with its
reply. What you write in the run's chat afterwards answers it.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.asking import ASKED, Asked, asked_text
from lamplighter.core.event_types import REPLY_READY
from lamplighter.core.job_ending import JobQuestion
from lamplighter.core.live_path import live_path
from lamplighter.core.user_message import is_outside
from lamplighter.ports import USER_MESSAGE, Event, JsonObject, from_stored


@dataclass(frozen=True, slots=True)
class OpenQuestion:
    """A question of a job's run that nothing has answered, and when it was asked."""

    question: JobQuestion
    at: str


def question_in(payload: JsonObject) -> JobQuestion | None:
    """Give the question a saved reply holds, or None."""
    saved = payload.get("question")
    return None if saved is None else from_stored(JobQuestion, saved)


def question_text(question: JobQuestion) -> str:
    """Give the question as text, for a place that shows no buttons."""
    return asked_text(as_asked(question))


def as_asked(question: JobQuestion) -> Asked:
    """Give the question in the form of one that a chat's run asks."""
    return Asked(question.text, question.answers, "you_do_it")


def question_of(events: Sequence[Event]) -> JobQuestion | None:
    """Give what a job's run in this session asked last, answered or not."""
    found = (question_in(e.payload) for e in reversed(events) if e.type == REPLY_READY)
    return next((question for question in found if question is not None), None)


def open_question(events: Sequence[Event]) -> OpenQuestion | None:
    """Give the session's question of a job's run that still waits, or None.

    Your next message there answers it, whatever it says, unless it asks
    something back. So does a newer question, one a run of a chat asked too.
    """
    found: OpenQuestion | None = None
    for event in live_path(events):
        if event.type == REPLY_READY:
            question = question_in(event.payload)
            if question is not None:
                found = OpenQuestion(question, event.at)
            elif event.payload.get("run_detail") == ASKED:
                found = None
        elif event.type == USER_MESSAGE and _answers(event.payload):
            found = None
    return found


def _answers(payload: JsonObject) -> bool:
    if is_outside(payload) or payload.get("job_id") is not None:
        return False
    pressed = payload.get("answers") is not None
    return pressed or not str(payload.get("text")).strip().endswith("?")

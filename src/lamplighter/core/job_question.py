"""The question a job's run asked you, and whether it still waits for an answer. Pure.

A job's run ends whether you answer or not, so its question is saved with its
reply. What you write in the run's chat afterwards answers it.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from lamplighter.core.asking import ASKED, Asked, asked_text
from lamplighter.core.event_types import REPLY_READY
from lamplighter.core.job_ending import JobQuestion
from lamplighter.core.live_path import live_path
from lamplighter.core.user_message import is_outside
from lamplighter.ports import USER_MESSAGE, Event, JsonObject, from_stored


@dataclass(frozen=True, slots=True)
class LastQuestion:
    """What a job's run asked you last in its session, when, and what became of it.

    `answer` is your message that answered it. A question a run of a chat asked
    there since takes its place, and then `waits` is false with no answer.
    """

    question: JobQuestion
    at: str
    answer: Event | None = None
    waits: bool = True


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


def last_question(events: Sequence[Event]) -> LastQuestion | None:
    """Give the newest question of a job's run in the session, or None with none.

    Your next message there answers it, whatever it says, unless it asks
    something back.
    """
    found: LastQuestion | None = None
    for event in live_path(events):
        question = question_in(event.payload) if event.type == REPLY_READY else None
        if question is not None:
            found = LastQuestion(question, event.at)
        elif found is None or not found.waits:
            continue
        elif event.type == USER_MESSAGE and _answers(event.payload):
            found = replace(found, answer=event, waits=False)
        elif event.payload.get("run_detail") == ASKED:
            found = replace(found, waits=False)
    return found


def _answers(payload: JsonObject) -> bool:
    if is_outside(payload) or payload.get("job_id") is not None:
        return False
    pressed = payload.get("answers") is not None
    return pressed or not str(payload.get("text")).strip().endswith("?")

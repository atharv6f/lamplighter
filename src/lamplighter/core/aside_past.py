"""What a job's run put aside for your yes, and what came of each change. Pure."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from lamplighter.core.answered_calls import AnsweredCall, answered_calls
from lamplighter.core.event_types import TOOL_RESULT
from lamplighter.core.harness_texts import UNSETTLED_REASONS
from lamplighter.core.held_texts import ChangeKey, change_key, held_back
from lamplighter.core.put_aside import (
    ASKED_AGAIN,
    FOLLOW_UP,
    LEFT_UNDONE,
    NOTHING_CAME_OF_IT,
    PutAside,
    put_aside_at,
)
from lamplighter.ports import RUN_END, RUN_STARTED, Event

WAITS = "it has no answer from them yet"
ASKED_LATER = "a later run asked them instead"
HELD_BACK = "it was held back when it was read first, and not sent"
_CAME_OF_IT = {
    "declined": "the person said no",
    "expired": "nobody answered in time, so it was not done",
    "denied": "a rule refused it",
    **{reason: "it isn't known whether it was done" for reason in UNSETTLED_REASONS},
}


@dataclass(frozen=True, slots=True)
class CameOfIt:
    """One change a job's run put aside, and what came of it, in words."""

    what: PutAside
    words: str


def came_of_it(events: Sequence[Event], run_id: str) -> tuple[CameOfIt, ...]:
    """Give what the job's run `run_id` put aside and what came of each.

    `events` are its session's. A run that was stopped or failed asked nothing
    afterwards, so what it put aside was not done.
    """
    seqs = [
        event.seq
        for event in events
        if event.type == TOOL_RESULT
        and event.run_id == run_id
        and event.payload.get("harness") == "put_aside"
    ]
    if not seqs:
        return ()
    follow_ups = {
        event.run_id
        for event in events
        if event.type == RUN_STARTED and event.payload.get("trigger") == FOLLOW_UP
    }
    # The newest answer of each call is the one that counts.
    answers: dict[ChangeKey, AnsweredCall] = {}
    after = [event for event in events if event.run_id in follow_ups]
    for call in answered_calls(after):
        answers[change_key(call)] = call
    newest = _newest_end(events, run_id)
    aside = put_aside_at(events, seqs).values()
    held = held_back(after, {one.key for one in aside})
    return tuple(
        CameOfIt(
            one,
            _held_words(held[one.key], newest)
            if one.key in held
            else _words(answers.get(one.key), newest),
        )
        for one in aside
    )


type _End = Literal["open", "done", "cut", "over"]


def _newest_end(events: Sequence[Event], run_id: str) -> _End:
    # How the newest run that could ask about it left things, the job's own or a
    # follow-up: open, ended well, cut short and asked again, or over for good.
    end: _End = "open"
    for event in events:
        if event.type == RUN_STARTED and event.payload.get("trigger") == FOLLOW_UP:
            end = "open"
            run_id = event.run_id or run_id
        elif event.type == RUN_END and event.run_id == run_id:
            again = event.payload.get("detail") in ASKED_AGAIN
            done = event.payload.get("reason") == "done"
            end = "done" if done else "cut" if again else "over"
    return end


def _held_words(instead: Sequence[AnsweredCall], end: _End) -> str:
    # What came of the texts written in the place of one that was held is what came
    # of the change. One that went out, or may have, counts before all others, or
    # the job's next run would send the same again.
    if all(each.harness in NOTHING_CAME_OF_IT for each in instead):
        # Once a follow-up ended well without it, one more asks about it.
        return HELD_BACK if end == "over" else WAITS
    out = [each for each in instead if _may_be_out(each)]
    return _words((out or instead)[-1], end)


def _may_be_out(answer: AnsweredCall) -> bool:
    if answer.harness is None:
        return not answer.is_error
    return answer.harness in UNSETTLED_REASONS


def _words(answer: AnsweredCall | None, end: _End) -> str:
    if answer is None:
        return "it was not done" if end == "over" else WAITS
    if answer.harness in LEFT_UNDONE:
        # A follow-up that ended well chose not to do it.
        return WAITS if end in ("open", "cut") else "it was not done"
    if answer.harness is None:
        return "it failed" if answer.is_error else "it was done"
    return _CAME_OF_IT.get(answer.harness, "it was not done")

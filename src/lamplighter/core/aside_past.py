"""What a job's run put aside for your yes, and what came of each change. Pure."""

from collections.abc import Mapping, Sequence, Set
from dataclasses import dataclass
from typing import Literal

from lamplighter.core.answered_calls import AnsweredCall, answered_calls
from lamplighter.core.event_types import TOOL_RESULT
from lamplighter.core.harness_texts import UNSETTLED_REASONS
from lamplighter.core.job_sends import reads_of_sends
from lamplighter.core.put_aside import (
    ASKED_AGAIN,
    FOLLOW_UP,
    LEFT_UNDONE,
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


# What makes two calls the same change.
type _Key = tuple[str, str, str]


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
    answers: dict[_Key, AnsweredCall] = {}
    after = [event for event in events if event.run_id in follow_ups]
    for call in answered_calls(after):
        answers[PutAside(call.name, call.arguments, "").key] = call
    newest = _newest_end(events, run_id)
    aside = put_aside_at(events, seqs).values()
    held = _held_back(after, answers, {one.key for one in aside})
    return tuple(
        CameOfIt(
            one,
            _held_words(held[one.key], newest)
            if one.key in held
            else _words(answers.get(one.key), newest),
        )
        for one in aside
    )


def _held_back(
    after: Sequence[Event], answers: Mapping[_Key, AnsweredCall], asked: Set[_Key]
) -> dict[_Key, AnsweredCall | None]:
    # Each text that was held before it went out, with the answer to the one written
    # in its place, None for none. What came of the new text is what came of the
    # change, or the job's next run would send it again.
    found: dict[_Key, AnsweredCall | None] = {}
    for read in reads_of_sends(after):
        there = {
            key: call
            for key, call in answers.items()
            if call.name == read.tool and call.arguments.get(read.place) == read.to
        }
        written = [call for key, call in there.items() if key not in asked]
        again = written[-1] if written else None
        refused = (key for key in asked & set(there) if there[key].harness == "denied")
        found.update(dict.fromkeys(refused, again))
    return found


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


def _held_words(again: AnsweredCall | None, end: _End) -> str:
    if again is None:
        return WAITS if end in ("open", "cut") else HELD_BACK
    return _words(again, end)


def _words(answer: AnsweredCall | None, end: _End) -> str:
    if answer is None:
        return "it was not done" if end == "over" else WAITS
    if answer.harness in LEFT_UNDONE:
        # A follow-up that ended well chose not to do it.
        return WAITS if end in ("open", "cut") else "it was not done"
    if answer.harness is None:
        return "it failed" if answer.is_error else "it was done"
    return _CAME_OF_IT.get(answer.harness, "it was not done")

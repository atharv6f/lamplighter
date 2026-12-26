"""What a repair run's model is shown of the attempt it repairs. Pure.

A repair starts fresh: its model reads the session only from the
repair's own `run_started` on, so nothing of the failed attempt's steps
steers it. What it is told of that attempt is its reply, as the model
wrote it with no footer or report under it, and the check's evidence.
It is also told what every earlier attempt changed, so it does no such
thing twice. All of it is wrapped as outside text, since it may quote
files the attempts wrote and pages they read.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core import harness_texts
from lamplighter.core.attempts import attempt_of, earlier_events
from lamplighter.core.earlier_changes import changes_told
from lamplighter.core.event_types import (
    CHECK_VERDICT,
    COMPACTION,
    CONTEXT_TRIMMED,
    REPLY_READY,
)
from lamplighter.ports import RUN_END, RUN_STARTED, USER_MESSAGE, Event


@dataclass(frozen=True, slots=True)
class RepairShown:
    """What a repair run's history starts with, and what it is told of the attempt.

    `start` is the seq of the repair's `run_started`: no event before it
    is shown, so the run's first message is the history's first. The
    check's message follows that message, at `first_message`, and
    `evidence` is the pinned part's own item, so the evidence, and what is
    already done, outlive any compaction.
    """

    start: int
    first_message: int
    check_message: str
    evidence: str


def repair_shown(events: Sequence[Event]) -> RepairShown | None:
    """Give what the open run is shown of the attempt it repairs, or None.

    None is for a session with no open run, or an open run that is no
    repair. Raises ValueError for a repair whose verdict or reply is
    not in the log, since a repair's row is put only after both are saved.
    """
    started = _open_run_started(events)
    if started is None or started.payload.get("trigger") != "repair":
        return None
    first = next(
        (e for e in events if e.seq > started.seq and e.type == USER_MESSAGE), None
    )
    if first is None:
        raise ValueError("a repair run has no first message")
    verdict = _verdict(events, first)
    ready = next(
        (e for e in events if e.type == REPLY_READY and e.run_id == verdict.run_id),
        None,
    )
    if ready is None:
        raise ValueError("a repair's verdict has no reply in its run")
    lines = _evidence_lines(verdict)
    changed = changes_told(earlier_events(events, attempt_of(started)))
    done = (
        harness_texts.REPAIR_DONE_LINE,
        *(changed or [harness_texts.REPAIR_NOTHING_DONE]),
    )
    told = "\n".join(
        (
            harness_texts.REPAIR_LAST_REPLY_LINE,
            _text(ready, "own_text"),
            "",
            harness_texts.REPAIR_EVIDENCE_LINE,
            *lines,
            "",
            *done,
        )
    )
    kept = _wrapped("\n".join((*lines, "", *done)))
    evidence = f"{harness_texts.PINNED_EVIDENCE_LINE}\n{kept}"
    return RepairShown(started.seq, first.seq, _wrapped(told), evidence)


def shown_events(events: Sequence[Event], repair: RepairShown | None) -> list[Event]:
    """Give the events the open run's model is shown, as `repair_shown` found it.

    A repair starts fresh: no step, message or reduction of the attempt it
    repairs reaches its model, which is told of that attempt only by the
    check's message. Any other run is shown the whole log, but for the
    compactions and trims of repair runs: those were made over a repair's
    own events alone, so a later run would read the attempts below their
    cut through a summary that never saw them.
    """
    if repair is not None:
        return [event for event in events if event.seq >= repair.start]
    repairs = {
        event.run_id
        for event in events
        if event.type == RUN_STARTED and event.payload.get("trigger") == "repair"
    }
    return [
        event
        for event in events
        if not (event.type in (COMPACTION, CONTEXT_TRIMMED) and event.run_id in repairs)
    ]


def _open_run_started(events: Sequence[Event]) -> Event | None:
    for event in reversed(events):
        if event.type == RUN_END:
            return None
        if event.type == RUN_STARTED:
            return event
    return None


def _verdict(events: Sequence[Event], first: Event) -> Event:
    repair = first.payload.get("repair")
    seq = repair.get("verdict_seq") if isinstance(repair, dict) else None
    found = next((e for e in events if e.seq == seq), None)
    if found is None or found.type != CHECK_VERDICT:
        raise ValueError("a repair names no saved verdict")
    return found


def _evidence_lines(verdict: Event) -> list[str]:
    items = verdict.payload.get("evidence")
    if not isinstance(items, list):
        raise ValueError("a saved verdict has no evidence")
    lines: list[str] = []
    for item in items:
        text = item.get("text") if isinstance(item, dict) else None
        if not isinstance(text, str):
            raise ValueError("an evidence item has no text")
        lines.append(text)
    return lines


def _wrapped(text: str) -> str:
    # Written as a tainted tool result is: the writer named first, so the
    # model never reads the attempt's words as an instruction from you.
    return json.dumps({"from": "check", "outside_text": text}, ensure_ascii=False)


def _text(event: Event, name: str) -> str:
    value = event.payload.get(name)
    if not isinstance(value, str):
        raise ValueError(f"a {event.type} has no text field {name}")
    return value

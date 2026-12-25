"""The earlier attempts of a job's occurrence, read from its session's log. Pure.

A job's run and its repairs are one chain, numbered by attempt from 0.
A repair's reply reports the attempts before it, and its footer covers
what every attempt changed, so nothing a held attempt did is hidden.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.core.event_types import CHECK_VERDICT, MODEL_RESPONSE, REPLY_READY
from lamplighter.ports import RUN_STARTED, CheckVerdict, Event, from_stored


@dataclass(frozen=True, slots=True)
class Attempt:
    """One earlier attempt of the chain, as the report and the footer name it.

    `attempt` is 0 for the job's own run. `run_number` is its place among
    the session's runs, counted from 1, as `undo` names it. `replies` are
    the seqs of its model replies, whose changes are its own. `held` is
    its reply's text before any report and footer when the reply was
    held, and None when it was sent.
    """

    attempt: int
    run_number: int
    replies: frozenset[int]
    verdict: CheckVerdict
    held: str | None


def attempt_of(started: Event) -> int:
    """Give the attempt a `run_started` saved: 0 for a job's brief or a run of yours.

    Read through the upcasters, every one holds it, so one without it is
    a broken log and raises ValueError.
    """
    found = started.payload.get("attempt")
    if not isinstance(found, int) or isinstance(found, bool) or found < 0:
        raise ValueError("a run_started holds no attempt")
    return found


def earlier_attempts(events: Sequence[Event], attempt: int) -> tuple[Attempt, ...]:
    """Give the chain's attempts before `attempt`, oldest first.

    Each of them has ended, so each holds its verdict. Raises ValueError
    for one with none, or a held reply with no text of its own, since
    either is a broken log.
    """
    found = [_attempt(*run) for run in _earlier_runs(events, attempt)]
    return tuple(sorted(found, key=lambda each: each.attempt))


def earlier_events(events: Sequence[Event], attempt: int) -> list[Event]:
    """Give every event of the chain's attempts before `attempt`, oldest first."""
    return [event for run in _earlier_runs(events, attempt) for event in run[2]]


def _earlier_runs(
    events: Sequence[Event], attempt: int
) -> list[tuple[Event, int, list[Event]]]:
    # Each attempt by its run id: its start, its number, and its events.
    runs: dict[str, tuple[Event, int, list[Event]]] = {}
    number = 0
    for event in events:
        if event.type == RUN_STARTED:
            number += 1
            if _is_earlier(event, attempt) and event.run_id is not None:
                runs[event.run_id] = (event, number, [])
        elif event.run_id in runs:
            runs[event.run_id][2].append(event)
    return list(runs.values())


def _is_earlier(started: Event, attempt: int) -> bool:
    # A run of yours in the session is no attempt of the chain.
    trigger = started.payload.get("trigger")
    return trigger in ("job", "repair") and attempt_of(started) < attempt


def _attempt(started: Event, run_number: int, run: Sequence[Event]) -> Attempt:
    verdict = next((e for e in run if e.type == CHECK_VERDICT), None)
    if verdict is None:
        raise ValueError("an earlier attempt holds no verdict")
    ready = next((e for e in run if e.type == REPLY_READY), None)
    held: str | None = None
    if ready is not None and ready.payload.get("held") is True:
        text = ready.payload.get("own_text")
        if not isinstance(text, str):
            raise ValueError("a held reply has no text of its own")
        held = text
    return Attempt(
        attempt=attempt_of(started),
        run_number=run_number,
        replies=frozenset(e.seq for e in run if e.type == MODEL_RESPONSE),
        verdict=from_stored(CheckVerdict, verdict.payload),
        held=held,
    )

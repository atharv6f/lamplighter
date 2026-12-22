"""The earlier attempts of a job's chain, as a repair reads them from the log."""

import dataclasses

import pytest

from lamplighter.core.attempts import Attempt, earlier_attempts
from lamplighter.core.check_step import verdict_payload
from lamplighter.ports import CheckOutcome, CheckVerdict, Event, Evidence, TextPart
from tests.run_history import SESSION, History, call
from tests.test_repairs import TIDY


def verdict_of(outcome: CheckOutcome, evidence: str = "Made up.") -> CheckVerdict:
    return CheckVerdict(
        outcome=outcome,
        strength="necessary_only",
        measured="none",
        evidence=(Evidence("note", evidence),),
        check_id=TIDY.name,
        check_hash=TIDY.hash,
        tainted=False,
    )


def attempt_run(
    history: History,
    place: int,
    trigger: str,
    attempt: int,
    held: bool,
) -> tuple[int, int]:
    """End one run with a call, a final text and a failed verdict.

    A repair follows each run of the chain's, held or not. Give the seqs
    of its two model replies.
    """
    history.start(
        "Brief.", f"m{place}", f"run-{place}", trigger=trigger, attempt=attempt
    )
    asked = history.step_with(call("call_a"))
    history.ran(call("call_a"))
    history.request()
    final = history.reply(TextPart(f"Try {place}."))
    evidence = f"Evidence {place}."
    history.add(
        "check_verdict", verdict_payload(verdict_of("fail", evidence), attempt, None)
    )
    repair = trigger != "message"
    history.ready(
        "Try.\n\n[Failed its check, notes-tidy: made up.]", held=held, repair=repair
    )
    # Its own text is the reply without the footer under it.
    ready = history.events[-1]
    own = {**ready.payload, "own_text": f"Try {place}." if repair else None}
    history.events[-1] = dataclasses.replace(ready, payload=own)
    history.end()
    return asked.seq, final.seq


def three_runs() -> tuple[History, dict[int, tuple[int, int]]]:
    """A job's held attempt, a run of yours, then a held repair, all ended."""
    history = History(SESSION)
    replies = {
        0: attempt_run(history, 0, "job", 0, held=True),
        -1: attempt_run(history, 1, "message", 0, held=False),
        1: attempt_run(history, 2, "repair", 1, held=True),
    }
    return history, replies


def test_the_chain_s_earlier_attempts_come_oldest_first_and_skip_your_runs() -> None:
    history, replies = three_runs()
    found = earlier_attempts(history.events, 2)
    assert found == (
        Attempt(
            0, 1, frozenset(replies[0]), verdict_of("fail", "Evidence 0."), "Try 0."
        ),
        # Its run number counts the run of yours before it.
        Attempt(
            1, 3, frozenset(replies[1]), verdict_of("fail", "Evidence 2."), "Try 2."
        ),
    )


def test_only_the_attempts_before_the_one_asked_are_earlier() -> None:
    history, _ = three_runs()
    assert [each.attempt for each in earlier_attempts(history.events, 1)] == [0]
    assert earlier_attempts(history.events, 0) == ()


def test_a_sent_reply_brings_no_held_text_back() -> None:
    # As an attempt that took your message, a repair follows it all the same.
    history = History(SESSION)
    attempt_run(history, 0, "job", 0, held=False)
    (found,) = earlier_attempts(history.events, 1)
    assert found.held is None


def without(events: list[Event], kind: str) -> list[Event]:
    return [event for event in events if event.type != kind]


def test_an_earlier_attempt_with_no_verdict_is_a_broken_log() -> None:
    history, _ = three_runs()
    with pytest.raises(ValueError, match="no verdict"):
        earlier_attempts(without(history.events, "check_verdict"), 2)


def test_a_held_reply_with_no_text_of_its_own_is_a_broken_log() -> None:
    history, _ = three_runs()
    events = [
        dataclasses.replace(event, payload={**event.payload, "own_text": None})
        if event.type == "reply_ready"
        else event
        for event in history.events
    ]
    with pytest.raises(ValueError, match="no text of its own"):
        earlier_attempts(events, 2)

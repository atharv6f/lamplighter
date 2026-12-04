"""The seeded check: its verdicts and wakes are the seed's, the same each time."""

import asyncio
import os
import subprocess
import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path

from lamplighter.ports import CheckOutcome, CheckRef, JobResult, WakeResult
from tests.script_check_kit import ref_of, result_of
from tests.sim.seeded_check import SeededCheck

REF = ref_of("made-up-check", b"# A made-up check.\n")


def _check(seed: int) -> SeededCheck:
    return SeededCheck(seed, {REF.name: REF.hash}, lambda result: result.session_id)


def _result(occurrence: str, attempt: int = 0, reply: str = "Made up.") -> JobResult:
    return replace(result_of(reply), session_id=occurrence, attempt=attempt)


def _outcome(
    check: SeededCheck, result: JobResult, ref: CheckRef = REF
) -> CheckOutcome:
    return asyncio.run(check.run(ref, result)).outcome


def _wake(check: SeededCheck, due_at: str, job_id: str = "job-1") -> WakeResult:
    return asyncio.run(check.wake(REF, job_id, due_at)).result


OCCURRENCES = [f"occurrence-{n}" for n in range(300)]


def first_verdicts() -> list[CheckOutcome]:
    """Give seed 7's verdicts on the first 40 occurrences, for another process."""
    return [_outcome(_check(7), _result(o)) for o in OCCURRENCES[:40]]


DUE = [f"2026-03-07T{n // 60:02d}:{n % 60:02d}:00.000Z" for n in range(300)]


def test_the_same_seed_occurrence_and_attempt_give_the_same_verdict() -> None:
    for occurrence in OCCURRENCES[:50]:
        for attempt in (0, 1, 2):
            result = _result(occurrence, attempt)
            assert _outcome(_check(7), result) == _outcome(_check(7), result)


def test_the_verdict_does_not_read_the_reply() -> None:
    for occurrence in OCCURRENCES[:50]:
        said = {_outcome(_check(7), _result(occurrence, reply=r)) for r in ("a", "b")}
        assert len(said) == 1


def test_the_verdict_changes_with_the_seed_the_occurrence_and_the_attempt() -> None:
    base = [_outcome(_check(7), _result(o)) for o in OCCURRENCES]
    other_seed = [_outcome(_check(8), _result(o)) for o in OCCURRENCES]
    next_attempt = [_outcome(_check(7), _result(o, 1)) for o in OCCURRENCES]
    assert base != other_seed
    assert base != next_attempt
    assert len(set(base)) > 1


def test_the_verdict_follows_the_occurrence_not_the_session() -> None:
    # Each session id names the occurrence it was given as its prefix.
    check = SeededCheck(7, {REF.name: REF.hash}, lambda r: r.session_id.split("/")[0])
    for occurrence in OCCURRENCES[:50]:
        first = _outcome(check, _result(f"{occurrence}/session-1"))
        assert _outcome(check, _result(f"{occurrence}/session-2")) == first
    one_session = SeededCheck(7, {REF.name: REF.hash}, lambda r: r.run_id)
    said = {
        _outcome(one_session, replace(_result("session-1"), run_id=o))
        for o in OCCURRENCES
    }
    assert len(said) > 1


def test_three_in_five_pass_and_the_rest_fail_or_are_unknown() -> None:
    counts = Counter(_outcome(_check(7), _result(o)) for o in OCCURRENCES)
    assert set(counts) == {"pass", "fail", "unknown"}
    assert 0.5 < counts["pass"] / len(OCCURRENCES) < 0.7


def test_a_wake_is_the_seed_s_for_each_occurrence() -> None:
    wakes = [_wake(_check(7), due) for due in DUE]
    assert wakes == [_wake(_check(7), due) for due in DUE]
    assert wakes != [_wake(_check(8), due) for due in DUE]
    assert set(wakes) == {"wake", "nothing_new", "unclear"}
    assert wakes != [_wake(_check(7), due, "job-2") for due in DUE]


def test_a_check_not_in_the_folder_is_still_unknown() -> None:
    gone = replace(REF, name="not-held")
    assert all(_outcome(_check(7), _result(o), gone) == "unknown" for o in OCCURRENCES)


def test_the_verdicts_are_the_same_whatever_python_s_hash_seed() -> None:
    # Python's own `hash` of a text changes with PYTHONHASHSEED, so a draw
    # that used it would give another verdict in another process.
    script = "from tests.sim import test_seeded_check as t\nprint(t.first_verdicts())\n"
    said = {
        subprocess.run(
            [sys.executable, "-c", script],
            env={**os.environ, "PYTHONHASHSEED": seed},
            capture_output=True,
            text=True,
            check=True,
            # The repo's root, from where the child imports this file.
            cwd=Path(__file__).parents[2],
        ).stdout
        for seed in ("1", "2")
    }
    assert len(said) == 1

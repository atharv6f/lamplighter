"""The Mac check of the memory test judges what it sees."""

from pathlib import Path

from lamplighter.app.config import load_config
from lamplighter.core.event_types import SPEND_NOTED
from lamplighter.ports import Event, JsonObject
from scripts.measure.memory_test_run import (
    CAP_DOLLARS,
    QUESTIONS,
    capped_settings_at,
    judged_test,
    noted_spend,
)

AT = "2026-12-18T07:00:00Z"


def _event(kind: str, payload: JsonObject, seq: int = 1) -> Event:
    return Event(
        session_id="made-up-session",
        seq=seq,
        pos=seq,
        event_id=f"made-up-{seq}",
        type=kind,
        v=1,
        payload=payload,
        at=AT,
        run_id="made-up-run",
        step=1,
        duration_ms=None,
        cause=None,
    )


def test_the_memory_test_settings_cap_the_day_at_the_measurement_s(
    tmp_path: Path,
) -> None:
    config = load_config(capped_settings_at(tmp_path, CAP_DOLLARS).settings)
    assert config.service.daily_dollars == CAP_DOLLARS


def _spends(runs: int, priced: int, unpriced: int) -> list[Event]:
    notes = [
        _event(SPEND_NOTED, {"micro_dollars": 5_000, "runs": 1, "by": "memory.test"})
        for _ in range(priced)
    ]
    notes += [
        _event(SPEND_NOTED, {"micro_dollars": None, "runs": 0, "by": "memory.test"})
        for _ in range(unpriced)
    ]
    notes += [
        _event(SPEND_NOTED, {"micro_dollars": None, "runs": 1, "by": "memory.test"})
        for _ in range(runs - priced)
    ]
    notes.append(_event("service_started", {}))
    return notes


def test_the_spend_noted_counts_runs_dollars_and_notes_with_no_price() -> None:
    assert noted_spend(_spends(runs=80, priced=78, unpriced=1)) == (80, 390_000, 3)


def _result(right_with: int, right_without: int) -> JsonObject:
    return {
        "questions": QUESTIONS,
        "right_with": right_with,
        "right_without": right_without,
        "from_own_facts": False,
        "model": "claude-made-up",
        "ran_at": AT,
    }


def test_a_test_done_with_memory_helping_and_every_run_noted_passes() -> None:
    assert judged_test("done", _result(40, 5), (80, 450_000, 0))[1]


def test_a_test_that_stopped_or_did_not_help_or_missed_runs_fails() -> None:
    result = _result(40, 5)
    assert not judged_test("failed", result, (80, 450_000, 0))[1]
    assert not judged_test("done", _result(5, 5), (80, 0, 0))[1]
    assert not judged_test("done", result, (79, 450_000, 0))[1]
    assert not judged_test("done", result, (80, 2_000_001, 0))[1]
    assert not judged_test("done", None, (80, 450_000, 0))[1]

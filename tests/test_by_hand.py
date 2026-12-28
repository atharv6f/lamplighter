"""The run ledger's row for a run you start by hand."""

import dataclasses

from lamplighter.core import BY_HAND_KEY_END, by_hand_row
from lamplighter.core.schedule import occurrence_key
from lamplighter.core.tick import tick
from lamplighter.ports import check_tick_rows, job_hash, job_json, job_session_id
from tests.schedule_kit import job, jobs_of, utc

HOURLY = jobs_of(job("hourly", every_minutes=60))


def test_a_run_by_hand_is_due_at_the_second_you_asked_and_running() -> None:
    row = by_hand_row(HOURLY[0], {}, utc("2026-11-30 07:12:34.567"), set())
    assert row.key == "hourly@2026-11-30T07:12:34Z" + BY_HAND_KEY_END
    assert row.due_at == "2026-11-30T07:12:34.000Z"
    assert row.claimed_at == "2026-11-30T07:12:34.567Z"
    assert (row.state, row.mode, row.reason, row.ended_at) == (
        "running",
        "by_hand",
        None,
        None,
    )
    assert row.session_id == job_session_id(row.key)
    text = job_json(HOURLY[0])
    assert (row.job_json, row.job_hash) == (text, job_hash(text))
    assert check_tick_rows([row], {}, (), "test") is None


def test_a_second_with_a_run_by_hand_already_takes_the_next_free_one() -> None:
    now = utc("2026-11-30 07:12:34")
    first = by_hand_row(HOURLY[0], {}, now, set())
    second = by_hand_row(HOURLY[0], {}, now, {first.key})
    third = by_hand_row(HOURLY[0], {}, now, {first.key, second.key})
    assert second.due_at == "2026-11-30T07:12:35.000Z"
    assert third.due_at == "2026-11-30T07:12:36.000Z"


def test_a_run_by_hand_at_a_due_time_never_takes_the_tick_s_key() -> None:
    # Asked at the very second the job is due: the tick's own row for that
    # time is still written, under a key the run by hand does not have.
    now = utc("2026-11-30 07:00:00")
    hand = by_hand_row(HOURLY[0], {}, now, set())
    assert hand.key != occurrence_key("hourly", now)
    found = tick(
        HOURLY,
        {"hourly": "2026-11-30T06:59:50.000Z"},
        {"hourly": hand.due_at},
        utc("2026-11-30 07:00:05"),
        frozenset(),
        {},
        frozenset(),
    )
    assert [row.key for row in found.rows] == [occurrence_key("hourly", now)]
    assert hand.key not in {row.key for row in found.rows}


def test_a_run_by_hand_keeps_the_hashes_of_the_job_s_check_now() -> None:
    checked = dataclasses.replace(HOURLY[0], check="notes-written")
    row = by_hand_row(
        checked, {"notes-written": "c" * 64}, utc("2026-11-30 07:12"), set()
    )
    assert (row.check_hash, row.wake_hash) == ("c" * 64, None)
    missing = by_hand_row(
        checked, {"notes-written": None}, utc("2026-11-30 07:12"), set()
    )
    assert missing.check_hash == "missing"

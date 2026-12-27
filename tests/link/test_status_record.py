"""The status record the owner link gives, made from the facts the status text uses."""

import dataclasses
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from lamplighter.core.link import status_record
from lamplighter.core.status_text import (
    Asking,
    Health,
    JobName,
    NextJob,
    StatusFacts,
    Working,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports import owner_wire

NOW = datetime(2026, 11, 26, 21, 40, 5, 678_000, tzinfo=UTC)
FACTS = StatusFacts(
    now=NOW,
    # Shown in your zone in the text, but always in UTC on the link.
    zone=ZoneInfo("Pacific/Chatham"),
    safe_mode=False,
    up_since=NOW - timedelta(hours=2),
    working=(),
    asking=(),
    spent_micro_dollars=1_234_567,
    cap_micro_dollars=3_000_000,
    runs=7,
    counted_day="2026-11-26",
    counted_zone="UTC",
    cap_runs=100,
    unpriced_calls=2,
    telegram_set_up=True,
    telegram_stopped=None,
    telegram_taken_since=None,
    from_others=0,
    heartbeat_set_up=False,
    last_ping=None,
    health=(),
)


def _harness(text: str) -> records.MarkedText:
    return records.MarkedText(text=text, source="harness", unseen=(), cut=False)


def test_an_idle_service_s_record_gives_the_day_against_its_caps() -> None:
    record = status_record(FACTS, reading=False, results_waiting=0, keep_here=False)
    assert record == records.Status(
        state="serving",
        now="2026-11-26T21:40:05.678Z",
        up_since="2026-11-26T19:40:05.678Z",
        working=(),
        asking=(),
        today=records.DayUse(
            day="2026-11-26",
            resets_at="2026-11-27T00:00:00.000Z",
            spent=1_234_567,
            cap=3_000_000,
            unpriced_calls=2,
            runs=7,
            cap_runs=100,
        ),
        phone=records.PhoneFacts(set_up=True, from_others=0),
        heartbeat=records.HeartbeatFacts(set_up=False),
        programs=(),
        next_jobs=(),
        unused_copies=0,
        results_waiting=0,
        keep_here=False,
    )


def test_the_state_is_safe_mode_then_reading_then_serving() -> None:
    safe = dataclasses.replace(FACTS, safe_mode=True, kept_messages=3)
    in_safe_mode = status_record(safe, reading=True, results_waiting=0, keep_here=False)
    assert in_safe_mode.state == "safe_mode"
    # Chosen as the service starts, so it began when the service did.
    assert in_safe_mode.safe_mode == records.SafeModeFacts(
        since="2026-11-26T19:40:05.678Z", kept_messages=3
    )
    reading = status_record(FACTS, reading=True, results_waiting=0, keep_here=False)
    assert (reading.state, reading.safe_mode) == ("reading", None)


def test_every_fact_is_carried_with_its_times_in_utc() -> None:
    notes = JobName("morning-notes", private=True, rehearsal=False)
    facts = dataclasses.replace(
        FACTS,
        working=(Working("sess-a", 3, "2026-11-26T21:30:00.000Z", notes),),
        asking=(Asking("shell", "sess-b", "2026-11-26T21:45:00.000Z", "ap-1"),),
        telegram_stopped="Unauthorized.",
        telegram_taken_since="2026-11-26T21:02:00.000Z",
        from_others=4,
        heartbeat_set_up=True,
        last_ping=NOW - timedelta(minutes=3),
        health=(
            Health("Phoenix", None),
            Health("Local model", NOW - timedelta(hours=1)),
        ),
        next_jobs=(NextJob(notes, NOW + timedelta(hours=10)),),
        jobs_problem="jobs.toml has a problem.",
        unused_copies=None,
        paused_since="2026-11-26T21:10:00.000Z",
    )
    record = status_record(facts, reading=False, results_waiting=5, keep_here=True)
    assert record.paused_since == "2026-11-26T21:10:00.000Z"
    named = records.JobName(job="morning-notes", private=True, rehearsal=False)
    assert record.working == (
        records.Working(
            session="sess-a", step=3, since="2026-11-26T21:30:00.000Z", job=named
        ),
    )
    assert record.asking == (
        records.Asking(
            question="ap-1",
            session="sess-b",
            tool="shell",
            closes_at="2026-11-26T21:45:00.000Z",
        ),
    )
    assert record.phone == records.PhoneFacts(
        set_up=True,
        stopped=_harness("Unauthorized."),
        taken_since="2026-11-26T21:02:00.000Z",
        from_others=4,
    )
    assert record.heartbeat.last_ping == "2026-11-26T21:37:05.678Z"
    assert record.programs == (
        records.Program(name="Phoenix"),
        records.Program(name="Local model", down_since="2026-11-26T20:40:05.678Z"),
    )
    # A private job is named: the link never leaves this Mac.
    assert record.next_jobs == (
        records.NextJob(job=named, at="2026-11-27T07:40:05.678Z"),
    )
    assert record.jobs_problem == _harness("jobs.toml has a problem.")
    assert (record.unused_copies, record.results_waiting, record.keep_here) == (
        None,
        5,
        True,
    )


def test_the_record_fits_the_contract_s_schema() -> None:
    record = status_record(FACTS, reading=False, results_waiting=0, keep_here=False)
    returns = records.StatusGetReturns(status=record, revs={}, at_pos=0)
    wire = owner_wire.to_wire(returns)
    read = owner_wire.read_result(records.StatusGetReturns, wire)
    assert read == returns


def test_the_day_is_the_one_the_spend_was_counted_for() -> None:
    # The clock passed midnight while the status was read: the sums are of
    # the day before, and so are the day and its reset.
    late = dataclasses.replace(FACTS, now=datetime(2026, 11, 27, 0, 0, 0, tzinfo=UTC))
    record = status_record(late, reading=False, results_waiting=0, keep_here=False)
    assert (record.today.day, record.today.resets_at) == (
        "2026-11-26",
        "2026-11-27T00:00:00.000Z",
    )


def test_a_character_from_the_jobs_file_that_cannot_be_seen_is_marked() -> None:
    line = 'jobs.toml: job "notes": brief​ is not a key of a job.'
    facts = dataclasses.replace(FACTS, jobs_problem=line)
    record = status_record(facts, reading=False, results_waiting=0, keep_here=False)
    assert record.jobs_problem == records.MarkedText(
        text=line,
        source="harness",
        unseen=(records.Unseen(start=29, end=30, name="ZERO WIDTH SPACE"),),
        cut=False,
    )

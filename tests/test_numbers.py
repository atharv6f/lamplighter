"""The numbers script, on made-up events and rows and on a store a chat wrote."""

from datetime import date
from typing import Any

import pytest

from lamplighter.ports import Event, event_id_for, out_id_for
from scripts.numbers import (
    Arrival,
    DayCost,
    Sending,
    configs_begun,
    idle_day_costs,
    inbound_lags,
    last_days,
    nearest_rank,
    outbound_lags,
    quiet_days,
    read_store,
    reply_times,
    report,
)
from tests.crash_table import world
from tests.crash_table.scenarios import SCENARIOS

SESSION = "sess-a"
DAY = date(2026, 3, 7)


def _event(seq: int, kind: str, at: str, run_id: str | None, **fields: Any) -> Event:
    return Event(
        session_id=SESSION,
        seq=seq,
        pos=seq,
        event_id=event_id_for(SESSION, seq),
        type=kind,
        v=1,
        payload=fields.pop("payload", {}),
        at=at,
        run_id=run_id,
        step=None,
        duration_ms=fields.pop("duration_ms", None),
        cause=fields.pop("cause", None),
    )


def test_nearest_rank_takes_the_value_at_the_rank_rounded_up() -> None:
    values = list(range(20, 0, -1))
    assert nearest_rank(values, 50) == 10
    assert nearest_rank(values, 95) == 19
    assert nearest_rank(values, 100) == 20
    assert nearest_rank([7], 95) == 7
    # Ranks that are not whole are rounded up: 9.5 to 10, and 2.5 to 3.
    assert nearest_rank(list(range(1, 11)), 95) == 10
    assert nearest_rank([5, 1, 4, 2, 3], 50) == 3
    with pytest.raises(ValueError):
        nearest_rank([], 50)


def test_an_idle_day_costs_what_jobs_and_repairs_spent() -> None:
    at, next_day = "2026-03-07T10:00:00.000Z", "2026-03-08T10:00:00.000Z"
    events = [
        _event(1, "run_started", at, "job", payload={"trigger": "job"}),
        _event(2, "model_response", at, "job", payload={"cost_micro_dollars": 300}),
        _event(3, "compaction", at, "job", payload={"cost_micro_dollars": 20}),
        _event(4, "run_started", at, "chat", payload={"trigger": "message"}),
        _event(5, "model_response", at, "chat", payload={"cost_micro_dollars": 900}),
        _event(6, "run_started", next_day, "fix", payload={"trigger": "repair"}),
        _event(7, "model_response", next_day, "fix", payload={}),
        _event(8, "model_response", next_day, "fix", payload={"cost_micro_dollars": 5}),
    ]
    days = [DAY, date(2026, 3, 8), date(2026, 3, 9)]
    assert idle_day_costs(events, days) == [
        DayCost(DAY, 320, True),
        DayCost(date(2026, 3, 8), 5, False),
        DayCost(date(2026, 3, 9), 0, True),
    ]


def _run(
    start: int, run_id: str, message: str, kind: str = "reply", **response: Any
) -> list[Event]:
    at = "2026-03-07T10:00:05.000Z"
    asked = {"model_name": "made-up-local"}
    ready = {"text": "x", "kind": kind}
    return [
        _event(start, "run_started", at, run_id, cause=message),
        _event(start + 1, "model_request", at, run_id, payload=asked),
        _event(start + 2, "model_response", at, run_id, **response),
        _event(start + 3, "reply_ready", at, run_id, payload=ready),
        _event(start + 4, "run_end", at, run_id),
    ]


def test_a_first_reply_is_timed_to_its_first_text_and_to_being_shown() -> None:
    came = Arrival("m1", "terminal", "x", "2026-03-07T10:00:02.000Z")
    timed = _run(1, "r1", "m1", duration_ms=2000, payload={"first_text_ms": 500})
    sent = Sending(
        out_id_for(SESSION, 4), "2026-03-07T10:00:05.000Z", "2026-03-07T10:00:05.250Z"
    )
    (time,) = reply_times(timed, {"m1": came}, {sent.out_id: sent})
    # The text came at 10:00:03.500: the reply's end, less 2 s, plus 0.5 s.
    assert (time.first_text_ms, time.shown_ms) == (1500, 3250)
    assert time.model == "made-up-local"


def test_a_reply_with_no_text_time_or_not_yet_sent_has_no_time() -> None:
    came = Arrival("m1", "terminal", "x", "2026-03-07T10:00:02.000Z")
    untimed = _run(1, "r1", "m1", duration_ms=2000)
    (time,) = reply_times(untimed, {"m1": came}, {})
    assert (time.first_text_ms, time.shown_ms) == (None, None)


def test_a_notice_has_a_shown_time_and_no_text_time() -> None:
    came = Arrival("m1", "terminal", "x", "2026-03-07T10:00:02.000Z")
    # The model said something before a limit ended the run with a notice.
    ended = _run(
        1, "r1", "m1", "notice", duration_ms=2000, payload={"first_text_ms": 5}
    )
    sent = Sending(out_id_for(SESSION, 4), "x", "2026-03-07T10:00:06.000Z")
    (time,) = reply_times(ended, {"m1": came}, {sent.out_id: sent})
    assert (time.first_text_ms, time.shown_ms) == (None, 4000)


def test_a_run_no_message_started_is_not_timed() -> None:
    assert reply_times(_run(1, "r1", "job-1"), {}, {}) == []


def test_inbound_lag_is_telegrams_only_in_whole_seconds_rounded_down() -> None:
    arrivals = [
        Arrival(
            "a", "telegram", "2026-03-07T10:00:00.000Z", "2026-03-07T10:00:01.900Z"
        ),
        Arrival(
            "b", "telegram", "2026-03-07T10:00:00.000Z", "2026-03-07T10:00:00.400Z"
        ),
        Arrival(
            "c", "terminal", "2026-03-07T10:00:00.000Z", "2026-03-07T10:00:09.000Z"
        ),
    ]
    assert inbound_lags(arrivals) == [1, 0]


def test_outbound_lag_counts_sent_rows_only() -> None:
    rows = [
        Sending("a", "2026-03-07T10:00:00.000Z", "2026-03-07T10:00:00.120Z"),
        Sending("b", "2026-03-07T10:00:00.000Z", None),
    ]
    assert outbound_lags(rows) == [120]


def test_a_quiet_day_has_no_message_and_no_run_of_yours() -> None:
    late, after = "2026-03-07T23:59:59.000Z", "2026-03-08T00:00:01.000Z"
    jobs = "2026-03-09T03:00:00.000Z"
    events = [
        _event(1, "run_started", late, "chat", payload={"trigger": "message"}),
        _event(2, "run_end", after, "chat"),
        _event(3, "run_started", jobs, "job", payload={"trigger": "job"}),
        _event(4, "run_end", jobs, "job"),
    ]
    came = Arrival("m1", "terminal", late, late)
    days = [DAY, date(2026, 3, 8), date(2026, 3, 9)]
    # The chat run went on past midnight, so the 8th is not quiet.
    assert quiet_days(events, [came], days) == [date(2026, 3, 9)]


def test_each_config_says_when_it_began() -> None:
    def start(seq: int, at: str, config: str) -> Event:
        fields = {"config_id": config, "code_revision": "rev+clean"}
        return _event(seq, "run_started", at, f"r{seq}", payload=fields)

    events = [
        start(1, "2026-03-01T08:00:00.000Z", "old"),
        start(2, "2026-03-07T09:00:00.000Z", "old"),
        start(3, "2026-03-08T14:02:30.000Z", "new"),
        start(4, "2026-03-20T00:00:00.000Z", "later"),
    ]
    assert configs_begun(events, DAY, date(2026, 3, 9)) == [
        "Config old, code rev+clean, from 2026-03-07",
        "Config new, code rev+clean, from 2026-03-08 14:02",
    ]


def test_the_report_names_quiet_days_and_unknown_costs() -> None:
    at, busy = "2026-03-07T10:00:00.000Z", "2026-03-08T10:00:00.000Z"
    events = [
        _event(1, "run_started", at, "job", payload={"trigger": "job"}),
        _event(2, "model_response", at, "job", payload={"cost_micro_dollars": 4000}),
        _event(3, "run_started", busy, "fix", payload={"trigger": "repair"}),
        _event(4, "model_response", busy, "fix", payload={}),
    ]
    came = Arrival("m9", "telegram", "2026-03-08T09:00:00.000Z", busy)
    lines = report({SESSION: events}, [came], [], [DAY, date(2026, 3, 8)])
    # These made-up runs saved no config, and the line says so.
    assert lines[1] == "Config None, code None, from 2026-03-07 10:00"
    assert lines[3:7] == [
        "Idle-day cost, jobs and repairs per day: at least median $0.0000, "
        "largest $0.0040",
        "  2026-03-07: $0.0040, no message from you",
        "  2026-03-08: at least $0.0000",
        "Days with no message from you: 1, at $0.0040",
    ]
    assert "Time to first reply: no samples" in lines
    assert "Delivery lag, Telegram to the inbox: 1 message" in lines
    assert "  p50 3600 s, p95 3600 s, largest 3600 s" in lines
    assert lines[-1] == "Delivery lag, outbox to sent: no samples"


def test_the_window_holds_runs_that_began_before_it() -> None:
    eve, morning = "2026-03-06T23:59:00.000Z", "2026-03-07T00:01:00.000Z"
    events = [
        _event(1, "run_started", eve, "job", payload={"trigger": "job"}),
        _event(
            2, "model_response", morning, "job", payload={"cost_micro_dollars": 5000}
        ),
        _event(3, "run_started", eve, "chat", payload={"trigger": "message"}),
        _event(4, "run_end", morning, "chat"),
    ]
    old = Arrival("m0", "telegram", "2026-03-06T23:58:00.000Z", eve)
    rows = [
        Sending("before", eve, "2026-03-06T23:59:01.000Z"),
        Sending("in", morning, "2026-03-07T00:01:02.000Z"),
    ]
    lines = report({SESSION: events}, [old], rows, [DAY])
    # The job began the day before, and its call that morning is counted.
    assert "  2026-03-07: $0.0050" in lines
    assert "Days with no message from you: 0" in lines
    # The message and the row from the day before are not in the lags.
    assert "Delivery lag, Telegram to the inbox: no samples" in lines
    assert lines[-2:] == [
        "Delivery lag, outbox to sent: 1 row",
        "  p50 2.0 s, p95 2.0 s, largest 2.0 s",
    ]


def test_the_days_are_the_whole_days_before_today() -> None:
    assert last_days(date(2026, 3, 10), 3) == [
        date(2026, 3, 7),
        date(2026, 3, 8),
        date(2026, 3, 9),
    ]


def test_a_store_a_chat_wrote_gives_a_first_reply_time() -> None:
    (scenario,) = [s for s in SCENARIOS if s.name == "note, allowed"]
    played = world.played(scenario)
    try:
        events, arrivals, sendings = read_store(played.folder)
    finally:
        world.remove(played)
    by_id = {a.event_id: a for a in arrivals}
    rows = {s.out_id: s for s in sendings}
    (time,) = [t for s in events.values() for t in reply_times(s, by_id, rows)]
    assert time.first_text_ms is not None and time.first_text_ms >= 0
    assert time.shown_ms is not None and time.shown_ms >= time.first_text_ms
    day = date.fromisoformat(time.received_at[:10])
    lines = report(events, arrivals, sendings, [day])
    assert lines[0] == f"Numbers for the 1 UTC days {day} to {day}"
    at = lines.index(f"Time to first reply on {time.model}: 1 reply")
    assert lines[at + 1].startswith("  p50 ")
    assert "Messages with no time to first reply: 0" in lines

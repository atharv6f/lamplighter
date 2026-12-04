"""What the screen's survey counts: your runs, and each day's results."""

import dataclasses
from datetime import date

from lamplighter.core import (
    Carrier,
    RunSpan,
    last_days,
    median_run,
    run_spans,
    survey_days,
    tainted_results,
)
from lamplighter.ports import Event
from tests.run_history import History, call

LONG = "Made-up page text. " * 200


def at(event: Event, when: str) -> Event:
    return dataclasses.replace(event, at=when)


def two_runs() -> list[Event]:
    history = History().start("Fetch it.", run_id="run-1")
    history.step_with(call("a", "web_fetch"))
    history.add("tool_result", {"call_id": "a", "text": LONG, "tainted": True})
    history.end()
    history.start("Again.", run_id="run-2")
    history.end()
    history.start("Killed.", run_id="run-3")
    times = {
        "run-1": ("2026-11-26T10:00:00.000Z", "2026-11-26T10:00:42.500Z"),
        "run-2": ("2026-11-27T23:59:59.000Z", "2026-11-28T00:00:01.000Z"),
        "run-3": ("2026-11-28T01:00:00.000Z", ""),
    }
    events: list[Event] = []
    for event in history.events:
        start, end = times[event.run_id or "run-1"]
        events.append(at(event, end if event.type == "run_end" else start))
    return events


def test_a_run_s_length_and_windows_come_from_its_events() -> None:
    events = two_runs()
    spans = run_spans(events, tainted_results(events))
    # 3,800 characters is three windows of 2,000 that overlap by 500.
    assert spans == (
        RunSpan("2026-11-26", 42_500, 3),
        RunSpan("2026-11-27", 2_000, 0),
    )


def test_the_median_run_takes_each_median_on_its_own() -> None:
    spans = [RunSpan("d", 9_000, 1), RunSpan("d", 1_000, 7), RunSpan("d", 5_000, 3)]
    assert median_run(spans) == (3, 5_000)
    assert median_run([]) is None


def test_the_days_end_today() -> None:
    assert last_days(date(2026, 11, 2), 3) == ("2026-10-31", "2026-11-01", "2026-11-02")


def carrier(key: str, when: str, text: str = "x") -> Carrier:
    return Carrier(key, "sess-a", 1, when, "real", "web_fetch", False, text)


def bench_carrier(key: str, when: str) -> Carrier:
    return Carrier(key, "bench-trial", 1, when, "bench", "read_file", False, "y")


def test_each_day_counts_its_own_results_runs_and_trials() -> None:
    carriers = [
        carrier("a", "2026-11-26T10:00:00.000Z", text=LONG),
        carrier("b", "2026-11-26T23:59:59.999Z"),
        carrier("c", "2026-11-25T10:00:00.000Z"),
        bench_carrier("d", "2026-11-26T10:00:00.000Z"),
    ]
    runs = [RunSpan("2026-11-26", 4_000, 3), RunSpan("2026-11-26", 2_000, 1)]
    counted = survey_days(("2026-11-26", "2026-11-27"), carriers, runs)
    assert [
        (d.day, d.results, d.windows, d.runs, d.median_run_ms, d.bench_results)
        for d in counted
    ] == [
        ("2026-11-26", 2, 4, 2, 3_000, 1),
        ("2026-11-27", 0, 0, 0, None, 0),
    ]

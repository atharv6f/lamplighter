"""The heartbeat pings in a period, counted from each start's schedule."""

import asyncio
import dataclasses
from datetime import UTC, datetime
from pathlib import Path

from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.app.link import OwnParts
from lamplighter.app.link.pings_left import pings_left
from lamplighter.app.link.privacy_left import privacy_left
from lamplighter.app.link.wire_privacy import PrivacyParts
from lamplighter.ports import Event, service_session_id
from lamplighter.ports.owner_records import PrivacyLeftParams, PrivacyLeftReturns
from tests.link.version_kit import version_link
from tests.run_history import History


def began(history: History, at: str, alive_before: str | None) -> None:
    """Save a start that pings, at `at`, after a process last alive then."""
    payload = {"every_s": 300, "to": "hc-ping.com", "alive_before": alive_before}
    made = history.add("pings_began", payload)
    history.events[-1] = dataclasses.replace(made, at=at)


def starts(*given: tuple[str, str | None]) -> list[Event]:
    history = History(service_session_id())
    for at, alive_before in given:
        began(history, at, alive_before)
    return history.events


def time(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(UTC)


def counted(
    events: list[Event], start: str, end: str, alive_now: str | None
) -> list[tuple[str, int]]:
    now = None if alive_now is None else time(alive_now)
    found = pings_left(events, start, end, now)
    return [(left.entry.at, left.entry.count) for left in found]


DAY_START, DAY_END = "2026-11-26T00:00:00.000Z", "2026-11-27T00:00:00.000Z"


def test_a_stretch_pings_at_its_start_and_every_five_minutes_until_alive() -> None:
    events = starts(("2026-11-26T07:00:00.000Z", None))
    assert counted(events, DAY_START, DAY_END, "2026-11-26T07:30:00.000Z") == [
        ("2026-11-26T07:00:00.000Z", 7)
    ]
    (left,) = pings_left(events, DAY_START, DAY_END, time("2026-11-26T07:30:00.000Z"))
    assert (left.entry.outward_kind, left.entry.to) == ("heartbeat", "hc-ping.com")
    assert left.entry.session == service_session_id()


def test_only_the_pings_inside_the_period_count() -> None:
    events = starts(("2026-11-26T07:00:00.000Z", None))
    alive = "2026-11-26T09:00:00.000Z"
    # From 07:12 up to, not including, 07:25: the pings at 07:15 and 07:20.
    assert counted(
        events, "2026-11-26T07:12:00.000Z", "2026-11-26T07:25:00.000Z", alive
    ) == [("2026-11-26T07:15:00.000Z", 2)]
    assert counted(events, DAY_START, "2026-11-26T07:00:00.000Z", alive) == []


def test_each_stretch_ends_where_the_next_start_says_it_was_last_alive() -> None:
    events = starts(
        ("2026-11-26T06:00:00.000Z", None),
        ("2026-11-26T07:00:00.000Z", "2026-11-26T06:20:00.000Z"),
    )
    assert counted(events, DAY_START, DAY_END, "2026-11-26T07:10:00.000Z") == [
        ("2026-11-26T06:00:00.000Z", 5),
        ("2026-11-26T07:00:00.000Z", 3),
    ]


def test_a_process_never_alive_after_its_start_pinged_once() -> None:
    events = starts(
        ("2026-11-26T06:00:00.000Z", None),
        ("2026-11-26T07:00:00.000Z", None),
    )
    assert counted(events, DAY_START, DAY_END, None) == [
        ("2026-11-26T06:00:00.000Z", 1),
        ("2026-11-26T07:00:00.000Z", 1),
    ]


def test_the_account_sums_each_ping_of_a_stretch(tmp_path: Path) -> None:
    link = version_link(tmp_path)
    link.saved(starts(("2026-11-26T07:00:00.000Z", None)))
    alive = datetime(2026, 11, 26, 7, 30, tzinfo=UTC)
    parts = PrivacyParts(jobs=InMemoryJobLedger(), alive_now=lambda: alive)
    link.context = dataclasses.replace(link.context, own=OwnParts([parts]))
    params = PrivacyLeftParams(from_=DAY_START, to=DAY_END)
    got = asyncio.run(privacy_left(link.context, params))
    assert isinstance(got, PrivacyLeftReturns), got
    assert [(e.outward_kind, e.count) for e in got.entries] == [("heartbeat", 7)]
    assert [(s.outward_kind, s.count) for s in got.sums] == [("heartbeat", 7)]


def test_a_last_heartbeat_older_than_the_start_means_one_ping() -> None:
    # The file still held an older process's heartbeat: the one between
    # never wrote it, so it pinged only at its start.
    events = starts(
        ("2026-11-26T06:00:00.000Z", None),
        ("2026-11-26T07:00:00.000Z", "2026-11-26T05:00:00.000Z"),
    )
    assert counted(events, DAY_START, DAY_END, None)[0] == (
        "2026-11-26T06:00:00.000Z",
        1,
    )

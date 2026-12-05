"""The soak's wakes for its sleeps, and when a sleep or a Wi-Fi drop may start."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from scripts.trial.soak_plan import Fault
from scripts.trial.soak_wakes import (
    SHORTEST_DROP,
    SHORTEST_SLEEP,
    may_start,
    wake_of,
    wakes_missing,
    zone_of,
)

BERLIN = ZoneInfo("Europe/Berlin")
# Wakes at 01:40 and 03:00 in Berlin in December, an hour ahead of UTC.
FIRST = Fault(datetime(2026, 12, 6, 0, 10, 0, tzinfo=UTC), 1_800.0)
SECOND = Fault(datetime(2026, 12, 7, 1, 20, 0, tzinfo=UTC), 2_400.0)
NOW = datetime(2026, 12, 6, 0, 10, 0, tzinfo=UTC)
IDLE_S = 600.0


def test_a_wake_is_the_sleep_s_end_on_the_mac_s_clock() -> None:
    assert wake_of(FIRST, BERLIN) == datetime(2026, 12, 6, 1, 40, 0)
    assert wake_of(SECOND, BERLIN) == datetime(2026, 12, 7, 3, 0, 0)


def test_a_wake_after_the_clocks_change_is_read_in_the_new_offset() -> None:
    # Berlin goes back an hour at 01:00 UTC on 25 October 2026, so 02:00 to
    # 03:00 comes twice, and the plan draws no wake in it.
    before = Fault(datetime(2026, 10, 24, 23, 20, tzinfo=UTC), 1_200.0)
    after = Fault(datetime(2026, 10, 25, 2, 0, tzinfo=UTC), 1_200.0)
    assert wake_of(before, BERLIN) == datetime(2026, 10, 25, 1, 40)
    assert wake_of(after, BERLIN) == datetime(2026, 10, 25, 3, 20)


def test_a_wake_not_armed_is_missing() -> None:
    armed = [datetime(2026, 12, 6, 1, 40, 0), datetime(2026, 12, 9, 9, 0, 0)]
    assert wakes_missing([FIRST, SECOND], BERLIN, armed) == [
        datetime(2026, 12, 7, 3, 0, 0)
    ]
    armed.append(datetime(2026, 12, 7, 3, 0, 0))
    assert wakes_missing([FIRST, SECOND], BERLIN, armed) == []


def test_a_wake_armed_a_second_off_is_missing() -> None:
    armed = [datetime(2026, 12, 6, 1, 40, 1), datetime(2026, 12, 7, 3, 0, 0)]
    assert wakes_missing([FIRST, SECOND], BERLIN, armed) == [
        datetime(2026, 12, 6, 1, 40, 0)
    ]


def test_a_fault_starts_once_the_mac_has_been_idle_10_minutes() -> None:
    assert may_start(FIRST, SHORTEST_SLEEP, NOW, IDLE_S) == "start"
    assert may_start(FIRST, SHORTEST_SLEEP, NOW, IDLE_S - 1) == "wait"
    # Idle that cannot be read is no idle.
    assert may_start(FIRST, SHORTEST_SLEEP, NOW, None) == "wait"


def test_a_fault_drawn_at_its_shortest_starts_a_moment_late() -> None:
    shortest = Fault(FIRST.at, SHORTEST_SLEEP.total_seconds())
    late = FIRST.at + timedelta(seconds=5)
    assert may_start(shortest, SHORTEST_SLEEP, late, IDLE_S) == "start"


@pytest.mark.parametrize(
    ("left", "shortest", "start"),
    [
        # A minute late is on time.
        (timedelta(minutes=19), SHORTEST_SLEEP, "start"),
        (timedelta(minutes=19) - timedelta(seconds=1), SHORTEST_SLEEP, "skip"),
        (timedelta(minutes=1), SHORTEST_DROP, "start"),
        (timedelta(minutes=1) - timedelta(seconds=1), SHORTEST_DROP, "skip"),
    ],
)
def test_a_fault_with_less_than_its_shortest_left_is_skipped(
    left: timedelta, shortest: timedelta, start: str
) -> None:
    now = FIRST.ends - left
    assert may_start(FIRST, shortest, now, IDLE_S) == start
    # Skipped whether or not the Mac is idle.
    if start == "skip":
        assert may_start(FIRST, shortest, now, None) == "skip"


def test_the_zone_is_named_by_where_localtime_links(tmp_path: Path) -> None:
    # As on a Mac: /etc/localtime links into a zoneinfo folder that is itself
    # a link to the folder of the version installed.
    version = tmp_path / "private/var/db/timezone/tz/2026a.1.0/zoneinfo"
    (version / "America/Argentina").mkdir(parents=True)
    (version / "America/Argentina/Buenos_Aires").write_bytes(b"")
    (tmp_path / "var/db/timezone").mkdir(parents=True)
    (tmp_path / "var/db/timezone/zoneinfo").symlink_to(version)
    link = tmp_path / "localtime"
    link.symlink_to(
        tmp_path / "var/db/timezone/zoneinfo/America/Argentina/Buenos_Aires"
    )
    assert zone_of(link) == ZoneInfo("America/Argentina/Buenos_Aires")


def test_a_link_to_no_known_zone_gives_none(tmp_path: Path) -> None:
    folder = tmp_path / "zoneinfo/Nowhere"
    folder.mkdir(parents=True)
    (folder / "Made_Up").write_bytes(b"")
    unknown = tmp_path / "unknown"
    unknown.symlink_to(folder / "Made_Up")
    assert zone_of(unknown) is None
    plain = tmp_path / "plain"
    plain.write_bytes(b"")
    assert zone_of(plain) is None

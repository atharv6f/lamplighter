"""The soak's wakes read back, and when a sleep or a Wi-Fi drop may start.

The plan gives the one `sudo` line that arms each sleep's wake at its
planned end. `pmset` reads a wake as a clock time in the Mac's zone with
no offset, and `pmset -g sched` gives them back the same way, so the zone
is read by name from where `/etc/localtime` links. A fault starts only
when the Mac has had no input for 10 minutes, and only while at least its
shortest length is left before its planned end, so a late start only
shortens it.
"""

from collections.abc import Sequence
from datetime import datetime, timedelta, tzinfo
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from scripts.trial.soak_plan import DROP_MINUTES, SLEEP_MINUTES, Fault

# How long the Mac must have had no key or pointer input before a fault.
IDLE_ENOUGH = timedelta(minutes=10)
SHORTEST_SLEEP = timedelta(minutes=SLEEP_MINUTES[0])
SHORTEST_DROP = timedelta(minutes=DROP_MINUTES[0])
# How late a fault may start and still count its shortest length as left.
# The script reaches a fault a moment after its time, and a fault drawn at
# its shortest would otherwise never start.
ON_TIME = timedelta(minutes=1)

type Start = Literal["start", "wait", "skip"]


def zone_of(localtime: Path) -> ZoneInfo | None:
    """Give the Mac's zone, by name, from where `/etc/localtime` links to.

    A zone by name knows when the clocks change, which a soak of three
    days may cross. A fixed offset, such as `datetime.astimezone()` gives,
    does not. None when the link names no zone this Python knows.
    """
    # With no `/zoneinfo/` in it, the name is empty, which names no zone.
    _, _, name = localtime.resolve().as_posix().partition("/zoneinfo/")
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return None


def wake_of(sleep: Fault, zone: tzinfo) -> datetime:
    """Give the sleep's wake as the Mac's clock shows it, with no zone."""
    return sleep.ends.astimezone(zone).replace(tzinfo=None)


def wakes_missing(
    sleeps: Sequence[Fault], zone: tzinfo, armed: Sequence[datetime]
) -> list[datetime]:
    """Give each sleep's wake that `pmset -g sched` does not show armed."""
    wakes = [wake_of(sleep, zone) for sleep in sleeps]
    return [wake for wake in wakes if wake not in armed]


def may_start(
    fault: Fault, shortest: timedelta, now: datetime, idle_s: float | None
) -> Start:
    """Say whether a fault due by `now` starts now, waits to try again, or is skipped.

    It is skipped once less than `shortest` is left before its planned end,
    the wake armed for a sleep, so the Mac never sleeps past a wake that
    has gone. A start within a minute of the fault's time is on time, and
    may leave up to that minute less. Otherwise it starts when the Mac has
    been idle long enough, and waits when not, or when the idle time cannot
    be read.
    """
    if fault.ends - now < shortest - ON_TIME:
        return "skip"
    if idle_s is None or idle_s < IDLE_ENOUGH.total_seconds():
        return "wait"
    return "start"

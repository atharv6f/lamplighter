"""Whether this day's caps let a run the trial starts now call a model.

A run past a daily cap ends at once with the cap's notice, before any
model call. A session judged on what its runs do then shows nothing: its
kills land with no run open, and each reply it times is the notice. The
day's spend counts every run of the store, whichever settings file made
it, so a day of hosted runs can leave a local session no room. The day
is the one the trial's service counts: UTC's, or the one that turns at
midnight in the zone its owner file asks for.
"""

import asyncio
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

from lamplighter.adapters.sqlite import SqliteEventLog, open_read_only
from lamplighter.app.config import Config
from lamplighter.app.owner import Owner, day_zone, read_owner
from lamplighter.core import UPCASTERS, DailyCaps, DayCaps, DayCount, Held
from lamplighter.ports import Clock, Failure

# How long a read waits on a write of the running trial.
READ_TIMEOUT_S = 5.0
STATE_FILE = "state.db"
_AT_ONCE = "each run would end at once, with no model call."


@dataclass(frozen=True, slots=True)
class NoRoom:
    """Why a run started now would end at once, or why that is not known, and the fix.

    `fix` is None where none is known beyond what `why` says: a store at
    an older layout says itself that the service must first bring it up
    to date.
    """

    why: str
    fix: str | None


def day_cap_reached(config: Config, clock: Clock) -> NoRoom | None:
    """Say why a run started now might end at once at a daily cap, or None.

    It reads the store as the service does, with the caps `config` sets,
    and writes nothing. Only the service may bring a store up to date, so
    one this code cannot read yet is no room to judge, and says why.
    """
    path = Path(config.store.dir) / STATE_FILE
    if not path.exists() or path.stat().st_size == 0:
        # No store made yet, or only its empty file: nothing spent or started.
        return None
    connection = open_read_only(path, READ_TIMEOUT_S)
    if isinstance(connection, Failure):
        return NoRoom(
            f"The trial's store could not be read: {connection.message}", None
        )
    try:
        log = SqliteEventLog(connection, UPCASTERS, config.store.max_record_bytes)
        zone = _day_zone(Path(config.store.dir))
        caps = DailyCaps(
            log,
            clock,
            Held(config.service.day_caps),
            lambda: zone,
        )
        used = asyncio.run(caps.used())
    finally:
        connection.close()
    if isinstance(used, Failure):
        return NoRoom(
            f"The trial's spend today could not be read: {used.message}", None
        )
    return _reached(used, caps.caps)


def after_midnight(zone: str) -> str:
    """Give what waits out a cap: the day's count starts again at its midnight."""
    if zone == "UTC":
        return "start the session after 00:00 UTC, when the day starts again."
    return f"start the session after midnight, {zone} time, when the day starts again."


def _day_zone(folder: Path) -> ZoneInfo:
    # As the service does, a file that does not read counts the UTC day.
    owner = read_owner(folder)
    return day_zone(Owner() if isinstance(owner, Failure) else owner)


def _day_named(zone: str) -> str:
    return "this UTC day" if zone == "UTC" else f"this day in {zone}"


def _reached(used: DayCount, caps: DayCaps) -> NoRoom | None:
    spent, started = used.micro_dollars, used.runs
    most_spent, most_started = caps.micro_dollars, caps.runs
    if most_spent is not None and spent >= most_spent:
        why = (
            f"The trial has spent {_dollars(spent)} {_day_named(used.zone)},"
            f" and its cap is {_dollars(most_spent)}: {_AT_ONCE}"
        )
        return NoRoom(why, after_midnight(used.zone))
    # The runs cap lets the run that reaches it start, and stops the next.
    if most_started is not None and started >= most_started:
        why = (
            f"The trial has started {started} runs {_day_named(used.zone)},"
            f" its cap: {_AT_ONCE}"
        )
        return NoRoom(why, after_midnight(used.zone))
    return None


def _dollars(micro_dollars: int) -> str:
    return f"${micro_dollars / 1_000_000:.2f}"

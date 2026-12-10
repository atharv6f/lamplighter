"""Whether this UTC day's caps leave the trial room for a session's runs.

A run past a daily cap ends at once with the cap's notice, before any
model call. A session judged on what its runs do then shows nothing: its
kills land with no run open, and each reply it times is the notice. The
day's spend counts every run of the store, whichever settings file made
it, so a day of hosted runs can leave a local session no room.
"""

import asyncio
from pathlib import Path

from lamplighter.adapters.sqlite import SqliteEventLog, open_read_only
from lamplighter.app.config import Config
from lamplighter.core import UPCASTERS, DailyCaps
from lamplighter.ports import Clock, Failure

# How long a read waits on a write of the running trial.
READ_TIMEOUT_S = 5.0
STATE_FILE = "state.db"


def day_cap_reached(config: Config, clock: Clock) -> str | None:
    """Say why a run started now would end at once at a daily cap, or None.

    It reads the store as the service does, with the caps `config` sets,
    and writes nothing. A store that cannot be read is no room, as the
    session could not tell.
    """
    path = Path(config.store.dir) / STATE_FILE
    if not path.exists():
        # A store not made yet has spent nothing and started nothing.
        return None
    connection = open_read_only(path, READ_TIMEOUT_S)
    if isinstance(connection, Failure):
        return f"The trial's store could not be read: {connection.message}"
    try:
        log = SqliteEventLog(connection, UPCASTERS, config.store.max_record_bytes)
        service = config.service
        caps = DailyCaps(log, clock, service.daily_dollars, service.daily_runs)
        used = asyncio.run(caps.used())
    finally:
        connection.close()
    if isinstance(used, Failure):
        return f"The trial's spend today could not be read: {used.message}"
    return _reached(used, caps.caps)


def _reached(used: tuple[int, int], caps: tuple[int, int]) -> str | None:
    spent, started = used
    most_spent, most_started = caps
    if spent >= most_spent:
        return (
            f"The trial has spent {_dollars(spent)} this UTC day,"
            f" and its cap is {_dollars(most_spent)}."
        )
    # The runs cap lets the run that reaches it start, and stops the next.
    if started >= most_started:
        return f"The trial has started {started} runs this UTC day, its cap."
    return None


def _dollars(micro_dollars: int) -> str:
    return f"${micro_dollars / 1_000_000:.2f}"

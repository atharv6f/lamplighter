"""The service's ticker: the heartbeat file, wakes after a sleep, the starts count."""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.heartbeat_file import write_heartbeat
from lamplighter.app.safe_mode import clear_starts
from lamplighter.ports import Clock, Failure

TICK_S = 15.0
# A tick this late means the Mac slept, or the process was stopped.
GAP_S = 30.0
# Up this long, the service is not crashing again and again.
SETTLED_S = 600.0
# After a wake, jobs wait this long. A wake may be one of macOS's dark
# wakes, a few seconds with the network still down, or a lid just opened
# before Wi-Fi joins, and a job run then fails on its first model call.
# Less than the scheduler's two minutes on time, so a job due at the wake
# still runs on time.
WAKE_SETTLE_S = 60.0
_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class TickerParts:
    """What the ticker writes and wakes.

    `folder` is the store's. `up_at` is the `monotonic` reading at the
    start. `safe_mode` keeps the count of starts as it is. `woken` is
    called after a gap, so the workers and the sender look again at once.
    Each of `watchers` is called at every tick, last, with the tick's
    `monotonic` reading, and keeps its own pace: the heartbeat ping and the
    health watch. `jobs` is the jobs part of the tick, skipped for a
    minute after each wake, and None in safe mode, where nothing runs.
    """

    folder: Path
    clock: Clock
    up_at: float
    safe_mode: bool
    woken: Callable[[], None]
    watchers: tuple[Callable[[float], Awaitable[None]], ...] = ()
    jobs: Callable[[], Awaitable[Failure | None]] | None = None


async def run_ticker(parts: TickerParts) -> Failure:
    """Tick every few seconds on `monotonic`, until a file or a store fails.

    The wall clock is read for what is written, never for when to tick, so
    a wall clock set back does not stop the ticks.
    """
    clock = parts.clock
    last: float | None = None
    counted = parts.safe_mode
    jobs_from = parts.up_at
    while True:
        at = clock.monotonic()
        failed = write_heartbeat(parts.folder, clock.now())
        if failed is not None:
            return failed
        if last is not None and at - last > GAP_S:
            _log.info(
                "A gap of %d s since the last tick: treated as a wake.", at - last
            )
            parts.woken()
            jobs_from = at + WAKE_SETTLE_S
        if not counted and at - parts.up_at >= SETTLED_S:
            cleared = clear_starts(parts.folder)
            if cleared is not None:
                return cleared
            counted = True
        for watch in parts.watchers:
            await watch(at)
        if parts.jobs is not None and at >= jobs_from:
            failed = await parts.jobs()
            if failed is not None:
                return failed
        last = at
        await clock.sleep(max(0.0, at + TICK_S - clock.monotonic()))

"""The heartbeat ping every five minutes, to the fail URL when the service is unwell."""

import logging
from collections.abc import Callable
from datetime import datetime

from lamplighter.adapters.heartbeat_ping import HeartbeatPing
from lamplighter.ports import Clock

PING_EVERY_S = 300.0
# A ping that keeps failing is logged once an hour, not at every try.
LOG_EVERY_S = 3600.0
_log = logging.getLogger(__name__)


class HeartbeatWatch:
    """Pings at the first tick, then each tick five minutes on `monotonic` after.

    `unwell()` says to ping the fail URL instead, so Healthchecks.io alerts
    you: in safe mode, and while another program reads the bot's messages.
    A ping that got through is kept in `last_ping`. A failure is logged at
    most once an hour, and never with the URL.
    """

    def __init__(
        self, ping: HeartbeatPing, clock: Clock, unwell: Callable[[], bool]
    ) -> None:
        """Ping through `ping`, at times read from `clock`."""
        self._ping = ping
        self._clock = clock
        self._unwell = unwell
        self._next_at: float | None = None
        self._logged_at: float | None = None
        self.last_ping: datetime | None = None

    async def __call__(self, at: float) -> None:
        """Ping, when this tick at `at` on `monotonic` is the one for it."""
        if self._next_at is not None and at < self._next_at:
            return
        self._next_at = at + PING_EVERY_S
        unwell = self._unwell()
        failed = await (self._ping.ping_fail() if unwell else self._ping.ping())
        if failed is None:
            self.last_ping = self._clock.now()
            return
        if self._logged_at is None or at - self._logged_at >= LOG_EVERY_S:
            self._logged_at = at
            _log.warning("The heartbeat ping failed: %s", failed.message)

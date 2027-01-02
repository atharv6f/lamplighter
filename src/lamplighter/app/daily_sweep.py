"""The service's daily run of the screen's sweep, at its first tick of each UTC day."""

import logging
import os
from collections.abc import Awaitable, Callable
from datetime import date
from pathlib import Path

from lamplighter.app.single_instance import lock_store
from lamplighter.ports import Clock, Failure

_log = logging.getLogger(__name__)


class DailySweep:
    """Sweeps the screen's datasets once a UTC day, holding the screen's lock.

    It is called at each tick of the service. `home` is the screen's folder
    and `sweep` the sweep, which may be run only under the lock. A day's
    sweep waits while a screen command holds the lock, and runs at the first
    tick after it lets go. A sweep that fails is logged and tried again the
    next day: deleting a session sweeps at once too, so this one is only
    the catch for a session kept here since.
    """

    def __init__(
        self, home: Path, sweep: Callable[[], Awaitable[Failure | None]], clock: Clock
    ) -> None:
        """Sweep the datasets under `home` with `sweep`, by the days of `clock`."""
        self._home = home
        self._sweep = sweep
        self._clock = clock
        self._swept_on: date | None = None

    async def __call__(self, at: float) -> None:
        """Sweep, unless today's sweep ran or a screen command holds the lock."""
        del at
        today = self._clock.now().date()
        # No folder is no screen set up, and nothing to sweep: the lock
        # would make the folder.
        if self._swept_on == today or not self._home.is_dir():
            return
        held = lock_store(self._home)
        if held is None:
            return
        try:
            failed = await self._sweep()
        except (OSError, ValueError) as error:
            # A settings file broken since the service started, or an entry
            # the sweep cannot remove, must not stop the service. It is a
            # failure like any other, tried again tomorrow.
            failed = Failure("unavailable", "none", str(error), "screen sweep")
        finally:
            os.close(held)
        self._swept_on = today
        if failed is not None:
            _log.warning("The screen's daily sweep failed: %s", failed.message)

"""Watches Phoenix and the local model beside the service, and says when one is down."""

import logging
from collections.abc import Awaitable, Callable, Mapping
from datetime import datetime

from lamplighter.core import Health
from lamplighter.ports import Clock, HealthCheck

# One tick that fails may be a program starting again; three in a row is down.
DOWN_AFTER_TICKS = 3
_log = logging.getLogger(__name__)


class HealthWatch:
    """Asks each program at every tick, and tells you once when it goes and comes back.

    `checks` holds each program's check by the name you are told. Once a
    program has failed three ticks in a row, `notice` gets `<name> is not
    answering.`, and once it answers again, `<name> is answering again.`
    """

    def __init__(
        self,
        checks: Mapping[str, HealthCheck],
        clock: Clock,
        notice: Callable[[str], Awaitable[None]],
    ) -> None:
        """Watch `checks`, telling `notice`, with the times of `clock`."""
        self._checks = checks
        self._clock = clock
        self._notice = notice
        self._failed: dict[str, int] = dict.fromkeys(checks, 0)
        self._first_failed: dict[str, datetime] = {}
        self._down_since: dict[str, datetime] = {}

    async def __call__(self, at: float) -> None:
        """Ask each program once."""
        del at
        for name, check in self._checks.items():
            failed = await check.health()
            if failed is None:
                await self._answered(name)
            else:
                await self._did_not_answer(name, failed.kind)

    def states(self) -> tuple[Health, ...]:
        """Give each program, and since when it is down if it is."""
        return tuple(Health(name, self._down_since.get(name)) for name in self._checks)

    async def _answered(self, name: str) -> None:
        self._failed[name] = 0
        self._first_failed.pop(name, None)
        if self._down_since.pop(name, None) is not None:
            _log.info("%s is answering again.", name)
            await self._notice(f"{name} is answering again.")

    async def _did_not_answer(self, name: str, kind: str) -> None:
        self._failed[name] += 1
        self._first_failed.setdefault(name, self._clock.now())
        if self._failed[name] == DOWN_AFTER_TICKS:
            self._down_since[name] = self._first_failed[name]
            _log.warning("%s is not answering: %s", name, kind)
            await self._notice(f"{name} is not answering.")

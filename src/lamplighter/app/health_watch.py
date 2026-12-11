"""Watches Phoenix and the local model beside the service, and says when one is down."""

import logging
from collections.abc import Mapping
from datetime import datetime

from lamplighter.app.link.tell import Telling, Told
from lamplighter.core import Health
from lamplighter.ports import Clock, Failure, HealthCheck

# One tick that fails may be a program starting again; three in a row is down.
DOWN_AFTER_TICKS = 3
_log = logging.getLogger(__name__)


class HealthWatch:
    """Asks each program at every tick, and tells you once when it goes and comes back.

    `checks` holds each program's check by the name you are told. Once a
    program has failed three ticks in a row, `teller` is told that it began
    to be down, `<name> is not answering.`, and once it answers again, that
    it ended, `<name> is answering again.` Each stretch is told once, a
    restart included: a program down before one is not told down again,
    and a program that came back while the service was off is told back at
    its first answer.
    """

    def __init__(
        self, checks: Mapping[str, HealthCheck], clock: Clock, teller: Telling
    ) -> None:
        """Watch `checks`, telling `teller`, with the times of `clock`."""
        self._checks = checks
        self._clock = clock
        self._teller = teller
        self._failed: dict[str, int] = dict.fromkeys(checks, 0)
        self._first_failed: dict[str, datetime] = {}
        self._down_since: dict[str, datetime] = {}
        # The programs that have answered since the start.
        self._answered_once: set[str] = set()

    async def __call__(self, at: float) -> Failure | None:
        """Ask each program once, and give the store's failure if telling met one."""
        del at
        for name, check in self._checks.items():
            failed = await check.health()
            if failed is None:
                told = await self._answered(name)
            else:
                told = await self._did_not_answer(name, failed.kind)
            if told is not None:
                return told
        return None

    def states(self) -> tuple[Health, ...]:
        """Give each program, and since when it is down if it is."""
        return tuple(Health(name, self._down_since.get(name)) for name in self._checks)

    async def _answered(self, name: str) -> Failure | None:
        self._failed[name] = 0
        self._first_failed.pop(name, None)
        was_down = self._down_since.pop(name, None) is not None
        first = name not in self._answered_once
        self._answered_once.add(name)
        if not (was_down or first):
            return None
        if was_down:
            _log.info("%s is answering again.", name)
        told = Told(
            kind="program_down",
            text=f"{name} is answering again.",
            needs_you=False,
            about={"program": name},
        )
        return await self._teller.ended(told)

    async def _did_not_answer(self, name: str, kind: str) -> Failure | None:
        self._failed[name] += 1
        self._first_failed.setdefault(name, self._clock.now())
        if self._failed[name] != DOWN_AFTER_TICKS:
            return None
        self._down_since[name] = self._first_failed[name]
        _log.warning("%s is not answering: %s", name, kind)
        told = Told(
            kind="program_down",
            text=f"{name} is not answering.",
            needs_you=True,
            about={"program": name},
        )
        return await self._teller.began(told)

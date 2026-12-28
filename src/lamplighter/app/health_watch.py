"""Watches Phoenix and the local model beside the service, and says when one is down."""

import logging
from collections.abc import Awaitable, Callable, Mapping
from datetime import datetime

from lamplighter.app.link.tell import Telling, Told
from lamplighter.core import QUICK_HEALTH_SECONDS, Health, ask_health
from lamplighter.ports import Clock, Failure, HealthCheck, JsonObject

# One tick that fails may be a program starting again; three in a row is down.
DOWN_AFTER_TICKS = 3
_log = logging.getLogger(__name__)


class HealthWatch:
    """Asks each program at every tick, and tells you once when it goes and comes back.

    `first` holds each program's check by the name you are told, and
    `now()` gives them anew at each tick, since you may choose another
    model. One that was down as it left is told as no longer used. Once a
    program has failed three ticks in a row, `teller` is told that it began
    to be down, `<name> is not answering.`, and once it answers again, that
    it ended, `<name> is answering again.` Each stretch is told once, a
    restart included: a program down before one is not told down again,
    and a program that came back while the service was off is told back at
    its first answer.
    """

    def __init__(
        self,
        first: Mapping[str, HealthCheck],
        now: Callable[[], Awaitable[Mapping[str, HealthCheck]]],
        clock: Clock,
        teller: Telling,
    ) -> None:
        """Watch the programs, telling `teller`, with the times of `clock`."""
        self._checks = first
        self._now = now
        self._clock = clock
        self._teller = teller
        self._failed: dict[str, int] = {}
        self._first_failed: dict[str, datetime] = {}
        self._down_since: dict[str, datetime] = {}
        # The programs that have answered since the start.
        self._answered_once: set[str] = set()

    async def __call__(self, at: float) -> Failure | None:
        """Ask each program once, and give the store's failure if telling met one."""
        del at
        self._checks = await self._now()
        for name in sorted(self._down_since.keys() - self._checks.keys()):
            told = await self._left(name)
            if told is not None:
                return told
        for name in self._checks:
            # A tick can't wait for a slow answer: one that takes too long is
            # taken for the Mac waking up. One slow answer tells you nothing.
            asked = await ask_health(self._checks, [name], QUICK_HEALTH_SECONDS)
            failed = asked[name]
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

    async def _left(self, name: str) -> Failure | None:
        self._failed[name] = 0
        self._first_failed.pop(name)
        del self._down_since[name]
        text = f"{name} is no longer used."
        about: JsonObject = {"program": name}
        return await self._teller.ended(Told("program_down", text, False, about))

    async def _did_not_answer(self, name: str, kind: str) -> Failure | None:
        self._failed[name] = self._failed.get(name, 0) + 1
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

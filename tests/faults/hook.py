"""The hook the port wrappers call: it counts the crash points passed, and kills at one.

Only writes are counted, and the count runs on across every process of a
run, so a kill names the n-th write of the whole run. A read is never
killed: a kill before it is the same as a kill after the write before it.
"""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from tests.crash_points import points_of
from tests.kill_kit import Killed
from tests.port_counter import When

type Point = tuple[int, When]


@dataclass(frozen=True, slots=True)
class Passed:
    """One write a run passed: its number in the run, its crash points, its call."""

    number: int
    points: tuple[str, ...]
    call: str


async def _raise_killed() -> None:
    raise Killed


def _raise_killed_at_once() -> None:
    raise Killed


class FaultHook:
    """Numbers each write of one process and kills the process at a planned point.

    `passed` is the run's list of writes, which outlives the process, so the
    next process numbers on from where this one died. By default a kill
    raises `Killed`, which ends a process of one task. `die` kills a
    process of many tasks another way: it must never return. `die_at_once`
    kills at a call that does not wait, such as an executor's `kill_all`,
    so it can only raise. Once the process has died, every later call of
    it dies at once too, so no task of a dead process reaches a port.
    """

    def __init__(
        self,
        passed: list[Passed],
        kills: Sequence[Point],
        die: Callable[[], Awaitable[None]] = _raise_killed,
        die_at_once: Callable[[], None] = _raise_killed_at_once,
    ) -> None:
        """Count onto `passed`, and kill at each point of `kills` that is reached."""
        self._passed = passed
        self._kills = frozenset(kills)
        self._die = die
        self._die_at_once = die_at_once
        self.dead = False
        # The counter numbers every call, reads too, and a call may run
        # inside another, so each call's write number is kept by its own.
        self._numbers: dict[int, int] = {}

    async def __call__(self, number: int, when: When, call: str) -> None:
        """Note a write before it runs, and kill the process if the plan says so."""
        if self._dies(number, when, call):
            await self._die()

    def at_once(self, number: int, when: When, call: str) -> None:
        """Note a write that does not wait, and kill the process if the plan says so."""
        if self._dies(number, when, call):
            self._die_at_once()

    def _dies(self, number: int, when: When, call: str) -> bool:
        # Notes the write, and says whether the process dies here.
        if self.dead:
            return True
        points = points_of(call)
        if not points:
            return False
        if when == "before":
            self._passed.append(Passed(len(self._passed) + 1, points, call))
            self._numbers[number] = len(self._passed)
        if (self._numbers[number], when) in self._kills:
            self.dead = True
        return self.dead

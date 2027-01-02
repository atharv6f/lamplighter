"""A clock for tests of races. Sleepers really wait, until the test moves time."""

import asyncio
import heapq
import threading
from collections.abc import Callable, Generator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta

from tests.fake_clock import START

# How many turns the event loop gets after each wake. A wake can start a
# chain of tasks that each wait their turn, and every store here answers
# without giving a turn, so a few dozen is plenty.
TURNS = 50


async def settle(turns: int = TURNS) -> None:
    """Give the event loop that many turns, so every task that can run, runs."""
    for _ in range(turns):
        await asyncio.sleep(0)


class WaitingClock:
    """Starts at zero and at START. `sleep` waits until `advance` passes its time.

    Sleepers wake one at a time, the earliest first, with the event loop
    given turns between each, so two sleepers wake in time order as they
    would on a real clock. A sleep of zero or less returns after one turn.
    `sleep_until` waits on the wall clock, and its sleepers join the same
    order, those with one time in the order they began. `step_wall` moves
    the wall clock alone, as a machine whose time is set: it wakes the
    `sleep_until` sleepers whose time it passes, and no `sleep`.
    """

    def __init__(self) -> None:
        self.seconds = 0.0
        self.wall_step = timedelta()
        self._held = 0
        self._sleepers: list[tuple[float, int, asyncio.Future[None]]] = []
        self._wall_sleepers: list[tuple[datetime, int, asyncio.Future[None]]] = []
        self._made = 0

    @contextmanager
    def holding(self) -> Generator[None]:
        """Mark real work under way that time must not jump past while it runs.

        Only the clock that jumps past threads reads the mark: the others
        move when the test moves them, or jump past any real work.
        """
        self._held += 1
        try:
            yield
        finally:
            self._held -= 1

    def monotonic(self) -> float:
        return self.seconds

    def now(self) -> datetime:
        return START + timedelta(seconds=self.seconds) + self.wall_step

    async def sleep_until(self, when: datetime) -> None:
        if when <= self.now():
            await asyncio.sleep(0)
            return
        woken = asyncio.get_running_loop().create_future()
        self._made += 1
        self._wall_sleepers.append((when, self._made, woken))
        await woken

    async def step_wall(self, seconds: float) -> None:
        """Move the wall clock alone, back or forward, and wake who it passes."""
        await settle()
        self.wall_step += timedelta(seconds=seconds)
        await self._wake_wall_sleepers()

    async def _wake_wall_sleepers(self) -> None:
        while True:
            # The same sum as `_next_wake`, so a sleeper it names is due here.
            base = START + self.wall_step
            due = [
                s
                for s in self._wall_sleepers
                if (s[0] - base).total_seconds() <= self.seconds
            ]
            if not due:
                return
            first = min(due, key=lambda s: (s[0], s[1]))
            self._wall_sleepers.remove(first)
            if not first[2].done():
                first[2].set_result(None)
            await settle()

    async def sleep(self, seconds: float) -> None:
        if seconds <= 0:
            await asyncio.sleep(0)
            return
        woken = asyncio.get_running_loop().create_future()
        self._made += 1
        heapq.heappush(self._sleepers, (self.seconds + seconds, self._made, woken))
        await woken

    @property
    def sleepers(self) -> int:
        """How many sleeps are waiting now, of both kinds."""
        live = [*self._sleepers, *self._wall_sleepers]
        return sum(1 for _, _, woken in live if not woken.done())

    async def advance(self, seconds: float) -> None:
        """Move time on, waking each sleeper whose time has come, in order."""
        target = self.seconds + seconds
        await settle()
        while True:
            wake_at = self._next_wake()
            if wake_at is None or wake_at > target:
                break
            self.seconds = max(self.seconds, wake_at)
            await self._wake_wall_sleepers()
            while self._sleepers and self._sleepers[0][0] <= self.seconds:
                _, _, woken = heapq.heappop(self._sleepers)
                if not woken.done():
                    woken.set_result(None)
                    await settle()
        self.seconds = target
        await self._wake_wall_sleepers()
        await settle()

    def _next_wake(self) -> float | None:
        # The monotonic reading at which the next sleeper of either kind wakes.
        times = [at for at, _, woken in self._sleepers if not woken.done()]
        base = START + self.wall_step
        times.extend(
            (when - base).total_seconds()
            for when, _, woken in self._wall_sleepers
            if not woken.done()
        )
        return min(times, default=None)


class JumpingClock(WaitingClock):
    """A waiting clock that moves time on by itself.

    Whenever every task is waiting, time jumps to the earliest sleeper, as
    on a real machine where nothing else happens in between. So a run with
    tools and timers ends at once in real time, with each wait in its true
    order and every reading of the clock as it would be.
    """

    def __init__(self) -> None:
        super().__init__()
        self._keeper: asyncio.Task[None] | None = None

    async def sleep(self, seconds: float) -> None:
        if self._keeper is None or self._keeper.done():
            self._keeper = asyncio.ensure_future(self._keep_time())
        await super().sleep(seconds)

    async def _keep_time(self) -> None:
        while True:
            await settle()
            wake_at = self._earliest()
            if wake_at is None:
                return
            await self.advance(wake_at - self.seconds)

    async def sleep_until(self, when: datetime) -> None:
        if self._keeper is None or self._keeper.done():
            self._keeper = asyncio.ensure_future(self._keep_time())
        await super().sleep_until(when)

    def _earliest(self) -> float | None:
        return self._next_wake()


class JumpingPastThreadsClock(JumpingClock):
    """A jumping clock that never jumps while a thread of the loop is at work.

    Work in a thread, such as the walk of the folder before a command,
    takes real time but little of it, so on a real machine no time limit
    passes during it. Only a thread that ends is waited for: each one the
    built-in tools start reads or writes one folder and ends. Nor does it
    jump while `holding` marks other such work, as the reaping of a
    command that was killed.
    """

    def __init__(self) -> None:
        super().__init__()
        self._threads: dict[asyncio.AbstractEventLoop, _CountedThreads] = {}

    async def sleep(self, seconds: float) -> None:
        self._count_threads()
        await super().sleep(seconds)

    async def sleep_until(self, when: datetime) -> None:
        self._count_threads()
        await super().sleep_until(when)

    async def _keep_time(self) -> None:
        threads = self._count_threads()
        while True:
            ended = threads.ended
            await settle()
            # A thread that ended during those turns may have woken a task that
            # has not had its own turns yet, so they are given again.
            if threads.ended != ended:
                continue
            if threads.busy or self._held:
                # A real wait, so the work gets the time it needs.
                await asyncio.sleep(0.001)
                continue
            wake_at = self._earliest()
            if wake_at is None:
                return
            await self.advance(wake_at - self.seconds)

    def _count_threads(self) -> "_CountedThreads":
        # Each process of a kill test runs its own loop, which shuts down
        # its own threads when it ends.
        loop = asyncio.get_running_loop()
        if loop not in self._threads:
            self._threads[loop] = _CountedThreads()
            loop.set_default_executor(self._threads[loop])
        return self._threads[loop]


class _CountedThreads(ThreadPoolExecutor):
    """The loop's threads, with a count of the jobs not yet done and of those done."""

    def __init__(self) -> None:
        super().__init__()
        self.busy = 0
        self.ended = 0
        self._lock = threading.Lock()

    def submit[**P, T](
        self, fn: Callable[P, T], /, *args: P.args, **kwargs: P.kwargs
    ) -> Future[T]:
        with self._lock:
            self.busy += 1
        # A future of its own, so that the loop is told of the end before the
        # job counts as done. A clock that looked in between would jump.
        told = Future[T]()
        told.set_running_or_notify_cancel()

        def work() -> None:
            try:
                told.set_result(fn(*args, **kwargs))
            except BaseException as error:
                told.set_exception(error)
            finally:
                with self._lock:
                    self.busy -= 1
                    self.ended += 1

        super().submit(work)
        return told

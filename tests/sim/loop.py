"""An event loop whose time jumps to the next timer instead of waiting for it."""

import asyncio
import selectors
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any, NoReturn

if TYPE_CHECKING:
    from _typeshed import FileDescriptorLike


class Deadlock(Exception):
    """Every task waits and no timer is set, so nothing could ever run again."""


class Spin(Exception):
    """The loop took many turns with no time passing, so it would never end.

    A task that never waits on a timer runs on and on at one moment, which
    on a Mac would hold the service busy forever.
    """


class OtherFileInSimulation(Exception):
    """A part of the simulated service asked the loop to watch a real file."""


class ProcessInSimulation(Exception):
    """A part of the simulated service tried to start a child process."""


# Far more turns than any moment of a stretch takes: the busiest moment of
# a drawn stretch takes about 50.
MOST_TURNS_AT_ONE_TIME = 10_000


class LoopTime:
    """The loop's time in seconds, one number that outlives every process of a stretch.

    A new process gets a new loop over the same `LoopTime`, so it starts at
    the moment the last one died and not at zero.
    """

    def __init__(self) -> None:
        self.seconds = 0.0

    def advance(self, seconds: float) -> None:
        """Move the time forward by `seconds`."""
        self.seconds += seconds


class _JumpingSelector(selectors.BaseSelector):
    """Never waits: a timeout moves the loop's time forward instead.

    It wraps a real selector because the loop's own wake-up pipe is a real
    socket, where a signal arrives. Every other file is refused, since a
    real file could only be ready after a real wait, and that wait would not
    move the loop's time.

    A refusal is kept in `refused` and raised again from the next `select`.
    asyncio registers some files from a callback, where an error is only
    logged, and the service's own code catches every error in places. Raised
    from `select`, the refusal ends the loop whatever caught it first.
    """

    def __init__(self, time: LoopTime) -> None:
        self._time = time
        self._inner = selectors.DefaultSelector()
        # True only while the loop is being built, when it registers its pipe.
        self.takes_new_files = True
        self.refused: Exception | None = None
        # The turns taken since the time last moved.
        self._turns_now = 0
        self._now = time.seconds

    def refuse(self, refusal: Exception) -> NoReturn:
        """Raise `refusal` now, and again from the next `select`."""
        self.refused = refusal
        raise refusal

    def register(
        self, fileobj: "FileDescriptorLike", events: int, data: Any = None
    ) -> selectors.SelectorKey:
        """Watch the loop's wake-up pipe. Refuse any other file."""
        if not self.takes_new_files:
            self.refuse(
                OtherFileInSimulation(f"the loop was asked to watch {fileobj!r}")
            )
        return self._inner.register(fileobj, events, data)

    def unregister(self, fileobj: "FileDescriptorLike") -> selectors.SelectorKey:
        """Stop watching a file."""
        return self._inner.unregister(fileobj)

    def modify(
        self, fileobj: "FileDescriptorLike", events: int, data: Any = None
    ) -> selectors.SelectorKey:
        """Change what is watched on a file already registered."""
        return self._inner.modify(fileobj, events, data)

    def select(
        self, timeout: float | None = None
    ) -> list[tuple[selectors.SelectorKey, int]]:
        """Give what is ready now. If nothing is, jump the time by `timeout`."""
        if self.refused is not None:
            # Cleared first, so the loop's own shutdown can run after it.
            refused, self.refused = self.refused, None
            raise refused
        if self._time.seconds != self._now:
            self._now, self._turns_now = self._time.seconds, 0
        self._turns_now += 1
        if self._turns_now > MOST_TURNS_AT_ONE_TIME:
            # Counted afresh, so the loop's own shutdown can run after it.
            self._turns_now = 0
            self.refuse(Spin(f"{MOST_TURNS_AT_ONE_TIME} turns at {self._now} s"))
        ready = self._inner.select(0)
        if ready:
            # A signal is waiting on the pipe, and on a Mac it would be
            # handled now, before any later timer.
            return ready
        if timeout is None:
            raise Deadlock("every task waits and no timer is set")
        self._time.advance(timeout)
        return []

    def close(self) -> None:
        """Close the real selector under this one."""
        self._inner.close()

    def get_map(self) -> Mapping["FileDescriptorLike", selectors.SelectorKey]:
        """Give the files being watched."""
        return self._inner.get_map()


class VirtualLoop(asyncio.SelectorEventLoop):
    """An asyncio loop on `LoopTime`. A day of timers takes no real time.

    asyncio asks its selector to wait until the next timer is due. This
    loop's selector moves the time to that timer and returns at once, so
    `asyncio.sleep` and every `call_later` behave as on a real loop, in the
    same order, without the wait.
    """

    def __init__(self, time: LoopTime) -> None:
        self._jumping = _JumpingSelector(time)
        super().__init__(self._jumping)
        # The base class registered the wake-up pipe while it was built.
        self._jumping.takes_new_files = False
        self._loop_time = time

    def time(self) -> float:
        """Give the loop's time, which asyncio reads to place every timer."""
        return self._loop_time.seconds

    def run_in_executor(
        self, executor: object, func: Callable[..., object], *args: object
    ) -> "asyncio.Future[object]":
        """Run a thread's work in place, at once, as the service table does.

        `asyncio.to_thread` comes here too. A real thread would end at a
        moment the loop cannot fix, so the tasks that run meanwhile would
        take their turns in another order on each run. Run in place, no time
        passes while the work runs, as on a Mac, where the service's thread
        work, such as reading the settings file, takes too little time for
        any limit to pass.
        """
        done: asyncio.Future[object] = self.create_future()
        try:
            done.set_result(func(*args))
        except Exception as error:
            # The work's own error, which the awaiting task meets, as it
            # would from a thread.
            done.set_exception(error)
        return done

    async def subprocess_exec(self, *args: object, **kwargs: object) -> NoReturn:
        """Refuse before the process starts. `create_subprocess_exec` comes here."""
        self._jumping.refuse(ProcessInSimulation(f"a process was asked for: {args!r}"))

    async def subprocess_shell(self, *args: object, **kwargs: object) -> NoReturn:
        """Refuse before the shell starts. `create_subprocess_shell` comes here."""
        self._jumping.refuse(ProcessInSimulation(f"a shell was asked for: {args!r}"))

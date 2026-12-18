"""Long work the owner link starts: its task, its progress, its cancel and its end.

An act that starts long work saves the work's row as `running`, with the
act, in one transaction, and answers at once. The work's task then runs
here. It says how far it has come as it goes, and at its end its row
moves to `done`, `failed` or `cancelled`.

No work outlives the process that ran it. A kill ends the task, and the
next start moves every row still `running` to `failed`
(`OperationStore.fail_running`). The work is not picked up again: you
can ask for it again. Safe mode runs the link again after a fault, in
the same process: the work the fault cut off, and work whose end could
not be saved, is failed the same way at the start of that next run.

A cancel only raises the work's flag. The work looks at it where it can
stop with what it has saved so far kept whole, and ends. Its row then
says `cancelled`, whatever the work gave.
"""

import asyncio
from collections.abc import Awaitable, Callable

from lamplighter.app.link.signals import SignalHub
from lamplighter.ports import Clock, Failure, OperationEnd, OperationStore, utc_text
from lamplighter.ports.json_value import JsonValue
from lamplighter.ports.owner_link import Refusal

# A watch hears of a piece of work's progress at most this often, so work
# that counts many small parts does not fill every watch's queue. Its
# start and its end are told at once.
PROGRESS_EVERY_S = 0.5
# How a row the link left running ends, at the link's next run.
CUT_OFF = Failure(
    kind="cancelled",
    effect="unknown",
    message="The owner link stopped before this work's end was saved. Start it again.",
    source="long_work",
)


class Progress:
    """What long work is given: a way to report how far it is, and its cancel flag."""

    def __init__(self, operation_id: str, work: "LongWork") -> None:
        """Report for the work saved under `operation_id`."""
        self._operation_id = operation_id
        self._work = work
        self._cancel_asked = False
        self._told_at: float | None = None
        self._telling: asyncio.Task[None] | None = None

    @property
    def cancel_asked(self) -> bool:
        """Whether you asked to cancel the work. The work stops when it next looks."""
        return self._cancel_asked

    async def step(self, done: int | None, of: int | None, line: str | None) -> None:
        """Save how far the work has come: parts done, of how many, and its line.

        A failed save is a fault the service ends on, so the work need not
        look at it.
        """
        saved = await self._work.store.progress(self._operation_id, done, of, line)
        if isinstance(saved, Failure):
            self._work.fault(saved)
            return
        self._tell()

    def ask_cancel(self) -> None:
        """Raise the cancel flag."""
        self._cancel_asked = True

    def close(self) -> None:
        """Drop a progress signal still due: the work's end is told on its own."""
        if self._telling is not None:
            self._telling.cancel()
            self._telling = None

    def _tell(self) -> None:
        # The hub reads the row when it gathers, so a signal told late
        # carries the newest progress, and one due already covers this step.
        if self._telling is not None:
            return
        now = self._work.clock.monotonic()
        if self._told_at is None or now - self._told_at >= PROGRESS_EVERY_S:
            self._told_now()
            return
        wait = self._told_at + PROGRESS_EVERY_S - now
        self._telling = asyncio.ensure_future(self._tell_after(wait))

    async def _tell_after(self, wait: float) -> None:
        await self._work.clock.sleep(wait)
        self._telling = None
        self._told_now()

    def _told_now(self) -> None:
        self._told_at = self._work.clock.monotonic()
        self._work.signals.operation_moved(self._operation_id)


# A piece of long work. It gives its result, as the record the call that
# started it names, in its wire form; a refusal, which its row saves as its
# failure; or a store's failure, which is a fault the service ends on.
type Work = Callable[[Progress], Awaitable[JsonValue | Refusal | Failure]]


class LongWork:
    """Runs each piece of long work in its own task, and ends its row when it ends."""

    def __init__(self, store: OperationStore, clock: Clock, signals: SignalHub) -> None:
        """Keep the rows in `store`, and tell `signals` of each change."""
        self.store = store
        self.clock = clock
        self.signals = signals
        self._running: dict[str, tuple[asyncio.Task[None], Progress]] = {}
        self._failed: asyncio.Future[Failure] | None = None
        # The work whose row is left running with no task: cancelled as
        # `until_failed` ended, or whose end could not be saved. The next
        # run fails these rows.
        self._left_running: list[str] = []

    def start(self, operation_id: str, work: Work) -> None:
        """Start the task of work whose row is saved as `running`."""
        progress = Progress(operation_id, self)
        task = asyncio.ensure_future(self._carried(operation_id, work, progress))
        task.add_done_callback(self._raised)
        self._running[operation_id] = (task, progress)
        self.signals.operation_moved(operation_id)

    def cancel(self, operation_id: str) -> None:
        """Raise the work's cancel flag, when it runs here. Ended work is left."""
        found = self._running.get(operation_id)
        if found is not None:
            found[1].ask_cancel()

    def running(self) -> tuple[str, ...]:
        """Give the id of each piece of work running now."""
        return tuple(self._running)

    async def until_failed(self) -> Failure:
        """Wait until a save of a piece of work fails, and give the failure.

        An exception in a work is raised here, so the service ends on it as
        a crash. When this ends or is cancelled, every task still running
        is cancelled with it. It may run again after it ends, as safe mode
        does: it first fails the rows a past run left running, then gives
        the next failure.
        """
        try:
            ended = await self._end_left_running()
            if ended is not None:
                return ended
            return await self._failure()
        finally:
            # Each is let go here, not in its own task: a task cancelled
            # before it began never runs its `finally`.
            for operation_id, (task, progress) in tuple(self._running.items()):
                task.cancel()
                progress.close()
                del self._running[operation_id]
                self._left_running.append(operation_id)
            # A cancel cancels the awaited future too, so the next run
            # waits on a new one.
            self._failed = None

    def fault(self, failure: Failure) -> None:
        """Note a failed save for the service to end on. The first is kept."""
        failed = self._failure()
        if not failed.done():
            failed.set_result(failure)

    async def _carried(self, operation_id: str, work: Work, progress: Progress) -> None:
        try:
            outcome = await work(progress)
            if isinstance(outcome, Failure):
                self._left_running.append(operation_id)
                self.fault(outcome)
                return
            at = utc_text(self.clock.now())
            ending = _ending(outcome, progress.cancel_asked, at)
            ended = await self.store.end(operation_id, ending)
            if isinstance(ended, Failure):
                self._left_running.append(operation_id)
                self.fault(ended)
                return
        finally:
            progress.close()
            # Gone already when `until_failed` cancelled it.
            self._running.pop(operation_id, None)
        self.signals.operation_moved(operation_id)
        self.signals.collections_changed(("operations",))

    async def _end_left_running(self) -> Failure | None:
        # Each row is ended only while it still runs: a task cancelled in
        # its own end's save may have ended it already. One whose end fails
        # stays in the list for the run after.
        while self._left_running:
            operation_id = self._left_running[0]
            row = await self.store.get(operation_id)
            if isinstance(row, Failure):
                return row
            if row is not None and row.state == "running":
                at = utc_text(self.clock.now())
                ending = OperationEnd(state="failed", at=at, failure=CUT_OFF)
                ended = await self.store.end(operation_id, ending)
                if isinstance(ended, Failure):
                    return ended
            self._left_running.pop(0)
            self.signals.operation_moved(operation_id)
            self.signals.collections_changed(("operations",))
        return None

    def _raised(self, task: asyncio.Task[None]) -> None:
        # A cancelled task is the service ending. A raised one is a bug.
        if task.cancelled():
            return
        error = task.exception()
        if error is None:
            return
        failed = self._failure()
        if not failed.done():
            failed.set_exception(error)

    def _failure(self) -> asyncio.Future[Failure]:
        if self._failed is None:
            self._failed = asyncio.get_running_loop().create_future()
        return self._failed


def _ending(outcome: JsonValue | Refusal, cancel_asked: bool, at: str) -> OperationEnd:
    # A cancel asked for wins over what the work gave: you asked it to stop.
    if cancel_asked:
        return OperationEnd(state="cancelled", at=at)
    if isinstance(outcome, Refusal):
        return OperationEnd(state="failed", at=at, failure=_failure_of(outcome))
    return OperationEnd(state="done", at=at, result=outcome)


def _failure_of(refused: Refusal) -> Failure:
    # The reason is kept in the detail, which is how `error_of` gives it back.
    return Failure(
        kind=refused.kind,
        effect=refused.effect,
        message=refused.message.text,
        source="long_work",
        retry_after_ms=refused.retry_after_ms,
        detail={"reason": refused.reason},
    )

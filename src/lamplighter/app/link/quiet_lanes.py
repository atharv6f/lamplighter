"""The wait for both lanes to be quiet, which an undo holds for as long as it works.

An undo checks each file it puts back against the one there now, and
reads the effects of other runs, so no turn of any session may write
while it works. The lanes are held for the whole of the work, not only
waited for, so no turn starts in between.
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from lamplighter.app.link.context import LinkContext
from lamplighter.app.worker_lanes import WorkerLanes
from lamplighter.core.link import SessionFold
from lamplighter.ports import Clock, Failure
from lamplighter.ports.owner_link import Refusal, refusal

# How long work waits for a turn to end before it is refused. Short on
# purpose: the acts of one connection are done in the order sent, so a
# stop sent after an undo waits behind it, at most this long.
QUIET_WAIT_S = 5.0
GOING_ON = "Work is going on in {chats}. Stop it, or try again once it ends."
# A turn that ended as the wait ran out leaves no session to name.
JUST_ENDED = "A turn was going on. Try again."


@dataclass(frozen=True)
class QuietLanes:
    """The service's two lanes, for work that must not run beside a turn.

    `workers` gives the lanes, or None where there are none: in safe mode,
    in the reader, and before the service has made them. No turn can be
    going on there, so work runs at once. `working` gives the sessions
    whose turn is going on now, the chat lane's first.
    """

    workers: Callable[[], WorkerLanes | None]
    working: Callable[[], tuple[str, ...]]
    clock: Clock

    async def held[T](
        self, context: LinkContext, work: Callable[[], Awaitable[T]]
    ) -> T | Refusal | Failure:
        """Do `work` with both lanes held, or refuse when a turn goes on too long.

        The work starts only once no turn of either lane is going on, and no
        turn starts until it ends. A turn still going on after
        `QUIET_WAIT_S` refuses with `work_going_on`, naming the chats at
        work, and the work is never started. A `Failure` is the store's,
        read as the chats are named.
        """
        lanes = self.workers()
        if lanes is None:
            return await work()
        entered = asyncio.Event()

        async def inside() -> T:
            entered.set()
            return await work()

        holding = asyncio.ensure_future(lanes.between_turns(inside))
        try:
            await self._first_of(holding, entered)
        except asyncio.CancelledError:
            # The caller went: the lanes are let go, or never taken.
            holding.cancel()
            raise
        if entered.is_set() or holding.done():
            return await holding
        # Still waiting for a lane: cancelled there, the work never starts.
        holding.cancel()
        await asyncio.wait((holding,))
        return await going_on(context, self.working())

    async def _first_of[T](
        self, holding: "asyncio.Future[T]", entered: asyncio.Event
    ) -> None:
        # Gives once the work is in, once the wait is over, or once the
        # lanes end without it, as a bug in them would.
        waits = (
            asyncio.ensure_future(entered.wait()),
            asyncio.ensure_future(self.clock.sleep(QUIET_WAIT_S)),
        )
        try:
            await asyncio.wait((holding, *waits), return_when=asyncio.FIRST_COMPLETED)
        finally:
            for wait in waits:
                wait.cancel()


async def going_on(
    context: LinkContext, sessions: tuple[str, ...]
) -> Refusal | Failure:
    """Refuse with `work_going_on`, naming each chat whose turn goes on.

    It carries no time to try again: when a turn ends is not known. A
    client sees the moment on the stream, when no session is working.
    """
    if not sessions:
        return refusal("work_going_on", JUST_ENDED)
    names: list[str] = []
    for session_id in sessions:
        fold = await context.feed.fold_of(session_id)
        if isinstance(fold, Failure):
            return fold
        names.append(_called(fold))
    return refusal("work_going_on", GOING_ON.format(chats=", ".join(names)))


def _called(fold: SessionFold) -> str:
    # A chat is called by the name you gave it, else by its id. Never by
    # its first words, which may be outside text, in the harness's message.
    session = fold.session
    if session is not None and session.name is not None:
        return f'"{session.name}"'
    return f"the chat {fold.session_id}"

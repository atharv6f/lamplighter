"""The wait for turns to end, for work that must not run beside them.

An undo waits for every turn: it checks each file it puts back against the
one there now, and reads the effects of other runs, so no session may write
while it works. Deleting a chat waits only for the turns of that chat. The
turns are held off for the whole of the work, not only waited for, so none
starts in between.
"""

import asyncio
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass

from lamplighter.app.link.context import LinkContext
from lamplighter.app.worker_lanes import WorkerLanes
from lamplighter.core.link import SessionFold, marked
from lamplighter.ports import Clock, Failure
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal, refusal

# How long work waits for a turn to end before it is refused. Short on
# purpose: the acts of one connection are done in the order sent, so a
# stop sent after an undo waits behind it, at most this long.
QUIET_WAIT_S = 5.0
GOING_ON = "Work is going on in {chats}. Stop it, or try again once it ends."
THIS_CHAT = "this chat"
NO_NAME = "a chat without a name"
# A turn that ended as the wait ran out leaves no session to name.
JUST_ENDED = "A turn was going on. Try again."
# How much of a chat's first message stands for its name.
FIRST_WORDS_SHOWN = 40


@dataclass(frozen=True)
class EveryTurn:
    """Work that waits for every chat and job, and holds them all off.

    `why` is a sentence the refusal begins with, for work where you would not
    expect that another chat is in its way.
    """

    why: str | None = None


@dataclass(frozen=True)
class TurnsOfItsSession:
    """Work that waits only for the turns of the session it is for."""


type Waits = EveryTurn | TurnsOfItsSession


@dataclass(frozen=True)
class QuietLanes:
    """The service's lanes, for work that must not run beside a turn.

    `workers` gives the lanes, or None where there are none: in safe mode,
    in the reader, and before the service has made them. No turn can be
    going on there, so work runs at once. `working` gives the sessions
    whose turn is going on now, the chat lane's first.
    """

    workers: Callable[[], WorkerLanes | None]
    working: Callable[[], tuple[str, ...]]
    clock: Clock

    async def held[T](
        self,
        context: LinkContext,
        work: Callable[[], Awaitable[T]],
        waits: Waits,
        session_id: str | None,
    ) -> T | Refusal | Failure:
        """Do `work` with the turns it waits for held off, or refuse.

        The work starts only once none of those turns is going on, and none
        starts until it ends. A turn still going on after `QUIET_WAIT_S`
        refuses with `work_going_on`, naming the chats at work, and the work
        is never started. `session_id` is the session the work is for, if it
        is for one. A `Failure` is the store's, read as the chats are named.
        """
        lanes = self.workers()
        if lanes is None:
            return await work()
        entered = asyncio.Event()

        async def inside() -> T:
            entered.set()
            return await work()

        holding = asyncio.ensure_future(_begun(lanes, inside, waits, session_id))
        try:
            await self._first_of(holding, entered)
        except asyncio.CancelledError:
            # The caller went: the lanes are let go, or never taken.
            holding.cancel()
            raise
        if entered.is_set() or holding.done():
            return await holding
        # Still waiting for a turn: cancelled there, the work never starts.
        holding.cancel()
        await asyncio.wait((holding,))
        return await self._refused(context, waits, session_id)

    async def _refused(
        self, context: LinkContext, waits: Waits, session_id: str | None
    ) -> Refusal | Failure:
        if isinstance(waits, EveryTurn):
            return await going_on(context, self.working(), session_id, waits.why)
        at_work = () if session_id is None else (session_id,)
        return await going_on(context, at_work, session_id)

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


def _begun[T](
    lanes: WorkerLanes,
    work: Callable[[], Awaitable[T]],
    waits: Waits,
    session_id: str | None,
) -> Coroutine[None, None, T]:
    if isinstance(waits, EveryTurn):
        return lanes.between_turns(work)
    if session_id is None:
        raise ValueError("work that waits for its session's turns names no session")
    return lanes.between_turns_of(session_id, work)


async def going_on(
    context: LinkContext,
    sessions: tuple[str, ...],
    asked_about: str | None,
    why: str | None = None,
) -> Refusal | Failure:
    """Refuse with `work_going_on`, naming each chat whose turn goes on.

    The session `asked_about` is "this chat", as you have it in front of you.
    `why`, when given, comes first. The refusal carries no time to try again:
    when a turn ends is not known. A client sees the moment on the stream, when
    no session is working.
    """
    if not sessions:
        return refusal("work_going_on", JUST_ENDED)
    names: list[str] = []
    for session_id in sessions:
        if session_id == asked_about:
            names.append(THIS_CHAT)
            continue
        fold = await context.feed.fold_of(session_id)
        if isinstance(fold, Failure):
            return fold
        names.append(_called(fold))
    told = GOING_ON.format(chats=", ".join(names))
    return refusal("work_going_on", told if why is None else f"{why} {told}")


def _called(fold: SessionFold) -> str:
    # A chat is called by the name you gave it, and a job's run by its job. One
    # with no name is called by how your first message begins, as the list of
    # chats shows it. Never by its id, which says nothing to you.
    session = fold.session
    if session is None:
        return NO_NAME
    if session.name is not None:
        return f'"{session.name}"'
    if session.job is not None:
        return (
            "a job kept on this Mac"
            if session.job.kept_here
            else f"the job {session.job.job}"
        )
    words = _your_first_words(fold, session)
    return NO_NAME if words is None else f'"{words}"'


def _your_first_words(fold: SessionFold, session: records.Session) -> str | None:
    # The refusal is in the harness's voice, so it repeats only words you wrote
    # and can see whole: none from outside, and none with a character that does not
    # show, which the refusal could not point out. A helper's first words are not
    # yours, and a chat that was ever kept on this Mac keeps its words to itself.
    first = session.first_words
    if first is None or first.source != "you" or session.session_kind == "helper":
        return None
    if session.kept_here or fold.once_kept:
        return None
    words = " ".join(first.text.split())
    if marked(words, "you").unseen:
        return None
    if not first.cut and len(words) <= FIRST_WORDS_SHOWN:
        return words
    return f"{words[:FIRST_WORDS_SHOWN].rstrip()}…"

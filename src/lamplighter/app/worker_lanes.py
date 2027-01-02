"""The service's workers, one per lane, as the rest of the service sees them."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from functools import partial

from lamplighter.core import (
    CHAT_LANE,
    CODE_LANE,
    HANDED_LANE,
    LANES,
    Lane,
    ReadySessions,
    SessionLanes,
    Worker,
)
from lamplighter.ports import Failure


@dataclass(frozen=True)
class WorkerLanes:
    """Each lane's worker, all of which run at once.

    A coding session's turn can last an hour, and a job's many minutes, so
    each kind of work runs in a lane of its own and a chat is never kept
    waiting behind either. Each worker carries on one session of its lane at
    a time, and all read the same stores. `sessions` says which session each
    is carrying on, and is the one all of them claim a session from.
    """

    by_lane: Mapping[Lane, Worker]
    sessions: SessionLanes

    @property
    def chat(self) -> Worker:
        """The chat lane's worker."""
        return self.by_lane[CHAT_LANE]

    @property
    def handed(self) -> Worker:
        """The worker of the calls the app hands over."""
        return self.by_lane[HANDED_LANE]

    @property
    def code(self) -> Worker:
        """The coding lane's worker."""
        return self.by_lane[CODE_LANE]

    def _in_order(self) -> tuple[Worker, ...]:
        # The chat lane's comes first.
        return tuple(self.by_lane[lane] for lane in LANES if lane in self.by_lane)

    def working_for(self, channel: str) -> tuple[str, ...]:
        """Give the sessions working whose messages go to `channel`.

        The chat lane's comes first. After those being carried on come those
        whose run waits half way for a chat or for your Resume, so a stop
        still reaches them.
        """
        workers = self._in_order()
        found = (worker.working_session(channel) for worker in workers)
        carried = [session_id for session_id in found if session_id is not None]
        waiting = [each for worker in workers for each in worker.gave_way(channel)]
        return (*carried, *waiting)

    def holders(self) -> dict[str, str]:
        """Give each copy an open run holds, by its id, with that run's session.

        Only coding sessions work in a copy, so only the coding lane's runs
        hold one.
        """
        return self.code.holders()

    def wake(self) -> None:
        """Wake every worker, as a new row may be for any lane."""
        for worker in self._in_order():
            worker.wake.wake()

    def look_at_sign_ins(self) -> None:
        """Have each lane's runs that wait for a sign-in look for it now."""
        for worker in self._in_order():
            worker.look_at_sign_ins()

    def awaited_accounts(self) -> frozenset[tuple[str, str]]:
        """Give each account a run of a lane waits for, and when it was refused."""
        waited = (worker.awaited_accounts() for worker in self._in_order())
        return frozenset[tuple[str, str]]().union(*waited)

    async def mark_unfinished(self) -> Failure | None:
        """Make ready, each in its own lane, the sessions a kill left open."""
        for worker in self._in_order():
            failed = await worker.mark_unfinished()
            if failed is not None:
                return failed
        return None

    async def run_after_undos(self, lane: Lane) -> Failure:
        """Run a lane's worker once the chat lane has finished what a kill left undone.

        An undo a kill cut off puts the work folder back as you said yes to,
        so it comes before any other lane's run that may write there.
        """
        await self.chat.undos_finished()
        return await self.by_lane[lane].run()

    async def between_turns[T](self, work: Callable[[], Awaitable[T]]) -> T:
        """Do `work` with no turn of any lane going on, and none begun in it.

        An undo works this way. It checks each file it puts back against the
        one there now, and reads the effects other runs have done, so no
        turn of any session may write in between: a chat's or a job's on
        this Mac, or a coding session's in its copy and the ledger. An undo
        can thus wait out a long turn. The chat lane is waited for last, so
        chats go on meanwhile and are held only while `work` runs. The
        order is always the same, so two callers never hold a lane each.
        """
        held = work
        for worker in self._in_order():
            held = partial(worker.between_turns, held)
        return await held()

    async def between_turns_of[T](
        self, session_id: str, work: Callable[[], Awaitable[T]]
    ) -> T:
        """Do `work` with no turn of this session going on, and none begun in it.

        Every other session is carried on meanwhile. A chat's helpers run
        inside the chat's own turn, so holding the chat holds them too.
        """
        try:
            return await self.sessions.with_none_on(session_id, work)
        finally:
            # A worker that passed the session over looks again now, and not
            # only after its longest wait.
            self.wake()


def working_sessions(readies: tuple[ReadySessions, ...]) -> tuple[str, ...]:
    """Give the session each lane is carrying on now, the chat lane's first."""
    return tuple(ready.working for ready in readies if ready.working is not None)

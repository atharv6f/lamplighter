"""The service's two workers, one per lane, as the rest of the service sees them."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import partial

from lamplighter.core import ReadySessions, Worker
from lamplighter.ports import Failure


@dataclass(frozen=True)
class WorkerLanes:
    """The chat lane's worker and the coding lane's, which run at once.

    A coding session's turn can last an hour, so it runs in a lane of its
    own and a chat is never kept waiting behind it. Each worker carries on
    one session of its lane at a time, and both read the same stores.
    """

    chat: Worker
    code: Worker

    def working_for(self, channel: str) -> tuple[str, ...]:
        """Give the sessions working whose messages go to `channel`.

        The chat lane's comes first.
        """
        found = (
            self.chat.working_session(channel),
            self.code.working_session(channel),
        )
        return tuple(session_id for session_id in found if session_id is not None)

    def holders(self) -> dict[str, str]:
        """Give each copy an open run holds, by its id, with that run's session.

        Only coding sessions work in a copy, so only the coding lane's runs
        hold one.
        """
        return self.code.holders()

    def wake(self) -> None:
        """Wake both workers, as a new row may be for either lane."""
        self.chat.wake.wake()
        self.code.wake.wake()

    def look_at_sign_ins(self) -> None:
        """Have each lane's runs that wait for a sign-in look for it now."""
        self.chat.look_at_sign_ins()
        self.code.look_at_sign_ins()

    def awaited_accounts(self) -> frozenset[tuple[str, str]]:
        """Give each account a run of a lane waits for, and when it was refused."""
        return self.chat.awaited_accounts() | self.code.awaited_accounts()

    async def mark_unfinished(self) -> Failure | None:
        """Make ready, each in its own lane, the sessions a kill left open."""
        failed = await self.chat.mark_unfinished()
        return failed if failed is not None else await self.code.mark_unfinished()

    async def between_turns[T](self, work: Callable[[], Awaitable[T]]) -> T:
        """Do `work` with no turn of either lane going on, and none begun in it.

        An undo works this way. It checks each file it puts back against the
        one there now, and reads the effects other runs have done, so no
        turn of any session may write in between: a chat's on this Mac, or
        a coding session's in its copy and the ledger. An undo can thus wait
        out a long coding turn. That turn is waited for first, so chats go
        on meanwhile and the chat lane is held only while `work` runs. The
        order is always the same, so two callers never hold one lane each.
        """
        return await self.code.between_turns(partial(self.chat.between_turns, work))


def working_sessions(readies: tuple[ReadySessions, ...]) -> tuple[str, ...]:
    """Give the session each lane is carrying on now, the chat lane's first."""
    return tuple(ready.working for ready in readies if ready.working is not None)

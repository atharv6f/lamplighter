"""A message you took back is used up by the lanes with no run of its own."""

import asyncio
import dataclasses
import sqlite3
from pathlib import Path

from lamplighter.adapters.in_memory import InMemoryInbox
from lamplighter.core import TurnEnd, run_turn
from lamplighter.ports import Accepted, Failure, Inbound, InboxEntry
from tests.loop_kit import in_memory, in_order
from tests.model_by_request import ModelByRequest
from tests.question_kit import DONE
from tests.run_history import inbound
from tests.test_run_turn import SESSION, SPEC, sqlite_loop
from tests.test_service_worker import AT_1, AT_2, Service, chat
from tests.waiting_clock import JumpingClock


class TakingBack:
    """An inbox whose rows with these native ids read as taken back.

    The act that takes a message back marks its row in the SQLite store
    alone, so the worker's tests mark it here.
    """

    def __init__(self, inbox: InMemoryInbox, native_ids: set[str]) -> None:
        self._inbox = inbox
        self._native_ids = native_ids

    async def accept(self, inbound: Inbound) -> Accepted | Failure:
        """Save the message in the inbox underneath."""
        return await self._inbox.accept(inbound)

    async def pending(self) -> tuple[InboxEntry, ...] | Failure:
        """Give the rows underneath, the named ones marked taken back."""
        rows = await self._inbox.pending()
        if isinstance(rows, Failure):
            return rows
        return tuple(
            dataclasses.replace(
                row, taken_back=row.inbound.native_id in self._native_ids
            )
            for row in rows
        )

    async def mark_routed(
        self, inbox_id: int, session_id: str, seq: int
    ) -> None | Failure:
        """Route the row underneath."""
        return await self._inbox.mark_routed(inbox_id, session_id, seq)

    async def session_of(self, channel: str, native_id: str) -> str | None | Failure:
        """Give the session of the row underneath."""
        return await self._inbox.session_of(channel, native_id)


def taken_back(connection: sqlite3.Connection, native_id: str) -> None:
    # As the act marks it: the row waits, and says it was taken back.
    connection.execute(
        "UPDATE inbox SET taken_back = 1 WHERE native_id = ?", (native_id,)
    )


def test_a_new_session_s_message_taken_back_starts_it_and_runs_nothing(
    tmp_path: Path,
) -> None:
    async def scenario() -> None:
        loop, connection = sqlite_loop(tmp_path)
        try:
            await loop.inbox.accept(inbound("n1", "Book a table for two"))
            taken_back(connection, "n1")
            assert await run_turn(SESSION, SPEC, loop.deps) is None
            events = await loop.events(SESSION)
            assert [event.type for event in events] == ["session_started"]
            assert await loop.inbox.pending() == ()
            routed = connection.execute(
                "SELECT routed_session_id, routed_seq FROM inbox"
            ).fetchall()
            assert routed == [(SESSION, 1)]
            # A second turn finds nothing left to do.
            assert await run_turn(SESSION, SPEC, loop.deps) is None
            assert len(await loop.events(SESSION)) == 1
        finally:
            connection.close()

    asyncio.run(scenario())


def test_the_message_after_one_taken_back_runs_without_it(tmp_path: Path) -> None:
    async def scenario() -> None:
        loop, connection = sqlite_loop(tmp_path)
        try:
            await loop.inbox.accept(inbound("n1", "Book a table for two"))
            await loop.inbox.accept(inbound("n2", "What is the weather?"))
            taken_back(connection, "n1")
            ended = await run_turn(SESSION, SPEC, loop.deps)
            assert isinstance(ended, TurnEnd)
            events = await loop.events(SESSION)
            said = [e.payload["text"] for e in events if e.type == "user_message"]
            assert said == ["What is the weather?"]
            assert await loop.inbox.pending() == ()
        finally:
            connection.close()

    asyncio.run(scenario())


def test_a_message_with_words_kept_here_taken_back_keeps_nothing_here() -> None:
    loop = in_memory(ModelByRequest(in_order(*[DONE] * 10)), JumpingClock())
    assert isinstance(loop.inbox, InMemoryInbox)
    loop.inbox = TakingBack(loop.inbox, {"n1"})
    made = Service(loop)

    async def scenario() -> None:
        kept_here = dataclasses.replace(
            chat("n1", "sess-a", "terminal", AT_1), kept_here=True
        )
        await made.say(kept_here, chat("n2", "sess-a", "terminal", AT_2))
        await made.work_until(lambda: len(made.screen.sent) == 1)

    asyncio.run(scenario())
    assert made.specs == [False]
    events = asyncio.run(loop.events("sess-a"))
    said = [e.payload["text"] for e in events if e.type == "user_message"]
    assert said == [chat("n2", "sess-a", "terminal", AT_2).text]

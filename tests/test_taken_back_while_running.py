"""You take a message back while a run is open, before the run has read it."""

import asyncio
import dataclasses
from collections.abc import Callable

from lamplighter.adapters import ScriptedReply, ScriptedTool, ScriptedTools
from lamplighter.core import TurnEnd, run_turn
from lamplighter.ports import (
    Accepted,
    Failure,
    Inbound,
    Inbox,
    InboxEntry,
    JsonObject,
    ModelRequest,
    TextPart,
    ToolCallPart,
    ToolResult,
    ToolSpec,
)
from tests.loop_kit import Loop, in_memory
from tests.model_by_request import ModelByRequest, assistant_turns
from tests.model_samples import USAGE
from tests.run_history import SESSION, SPEC, inbound

ASKED, LATE, LATER = "What time is it?", "And the date?", "And the week?"
WAIT = ToolCallPart(id="call_1", name="wait", arguments={})
WAIT_SPEC = ToolSpec(name="wait", description="Wait.", arguments_schema={})


class TakingBack:
    """An inbox that gives the rows of some messages as taken back.

    `at_read` hears of each read, once it has its answer.
    """

    def __init__(self, inner: Inbox) -> None:
        self._inner = inner
        self.taken: set[str] = set()
        self.at_read: Callable[[tuple[InboxEntry, ...]], None] = lambda rows: None

    async def accept(self, inbound: Inbound) -> Accepted | Failure:
        """Save the message in the inbox underneath."""
        return await self._inner.accept(inbound)

    async def pending(self) -> tuple[InboxEntry, ...] | Failure:
        """Give the rows, those taken back by now marked so."""
        rows = await self._inner.pending()
        assert not isinstance(rows, Failure)
        found = tuple(
            dataclasses.replace(row, taken_back=row.inbound.native_id in self.taken)
            for row in rows
        )
        # What is taken back now is seen at the next read.
        self.at_read(rows)
        return found

    async def mark_routed(
        self, inbox_id: int, session_id: str, seq: int
    ) -> None | Failure:
        """Route the row underneath."""
        return await self._inner.mark_routed(inbox_id, session_id, seq)

    async def session_of(self, channel: str, native_id: str) -> str | None | Failure:
        """Give the session of the row underneath."""
        return await self._inner.session_of(channel, native_id)


def _with_one_wait(while_it_waits: Callable[[Loop, TakingBack], None]) -> list[str]:
    # The messages in the log after a run that waits once, in which two more
    # messages come in.
    async def scenario() -> list[str]:
        async def wait(arguments: JsonObject) -> ToolResult:
            del arguments
            await loop.inbox.accept(inbound("n2", LATE))
            await loop.inbox.accept(inbound("n3", LATER))
            while_it_waits(loop, inbox)
            return ToolResult(text="Waited.", is_error=False, effect="none")

        def replies(request: ModelRequest) -> ScriptedReply:
            if assistant_turns(request) == 0:
                return ScriptedReply((WAIT,), "tool_calls", USAGE)
            return ScriptedReply((TextPart(text="Noon."),), "end", USAGE)

        model = ModelByRequest(replies)
        loop = in_memory(model, tools=ScriptedTools([ScriptedTool(WAIT_SPEC, wait)]))
        inbox = TakingBack(loop.inbox)
        await inbox.accept(inbound("n1", ASKED))
        ended = await run_turn(
            SESSION, SPEC, dataclasses.replace(loop.deps, inbox=inbox)
        )
        assert isinstance(ended, TurnEnd) and ended.reason == "done"
        assert await inbox.pending() == ()
        assert len(model.requests) == 2
        events = await loop.events(SESSION)
        return [str(e.payload["text"]) for e in events if e.type == "user_message"]

    return asyncio.run(scenario())


def test_one_taken_back_during_a_run_is_not_read_and_the_other_is() -> None:
    assert _with_one_wait(lambda loop, inbox: inbox.taken.add("n2")) == [ASKED, LATER]


def test_one_taken_back_between_the_read_and_the_save_is_not_read() -> None:
    def at_the_next_read(loop: Loop, inbox: TakingBack) -> None:
        del loop
        inbox.at_read = lambda rows: inbox.taken.add("n2")

    assert _with_one_wait(at_the_next_read) == [ASKED, LATER]


def test_one_taken_back_just_before_its_run_starts_starts_none() -> None:
    async def scenario() -> None:
        model = ModelByRequest(lambda request: ScriptedReply((), "end", USAGE))
        loop = in_memory(model)
        inbox = TakingBack(loop.inbox)
        await inbox.accept(inbound("n1", ASKED))
        inbox.at_read = lambda rows: inbox.taken.add("n1")
        deps = dataclasses.replace(loop.deps, inbox=inbox)
        assert await run_turn(SESSION, SPEC, deps) is None
        assert [event.type for event in await loop.events(SESSION)] == [
            "session_started"
        ]
        assert model.requests == []
        assert await inbox.pending() == ()

    asyncio.run(scenario())

"""Whether a session is coding and kept here, read from its lines and its events."""

import asyncio
import dataclasses

from lamplighter.adapters.in_memory import InMemoryEventLog, InMemoryInbox
from lamplighter.app.session_kind import SessionKind, session_kind
from lamplighter.core.event_types import CHAT_SENT_OUT, READ_VERSION
from lamplighter.ports import (
    RUN_STARTED,
    Failure,
    InboxEntry,
    JsonObject,
    NewEvent,
    WorkspaceAsk,
    side_log_id,
    to_plain,
)
from tests.run_history import AT, inbound
from tests.workspace_kit import code_request

MAX_RECORD_BYTES = 100_000
CODER = "sess-code"
ASK = WorkspaceAsk("w" + "1" * 16, code_request())


class RoutedAsRead(InMemoryInbox):
    """An inbox whose first read routes each line, as a worker may meanwhile.

    The run's first event is saved, then the line taken out, as routing
    does, so the lines it gives are already gone.
    """

    def __init__(self, log: InMemoryEventLog) -> None:
        """Keep the log that routing saves the run to."""
        super().__init__(MAX_RECORD_BYTES)
        self._log = log

    async def pending(self) -> tuple[InboxEntry, ...] | Failure:
        """Route every line waiting, then give what is left: nothing."""
        waiting = await super().pending()
        assert not isinstance(waiting, Failure)
        for entry in waiting:
            asked: JsonObject = {
                "kept_here": entry.inbound.kept_here,
                "asked": to_plain(entry.inbound.workspace),
            }
            started = NewEvent(
                type=RUN_STARTED, v=1, payload=asked, at=AT, run_id="r-1"
            )
            assert await self._log.append(CODER, [started], 0) == 1
            assert await self.mark_routed(entry.inbox_id, CODER, 1) is None
        return await super().pending()


def kind_of_a_first_line(kept_here: bool) -> SessionKind | Failure:
    """Read the kind of a session whose first line is routed during the read."""
    log = InMemoryEventLog({}, MAX_RECORD_BYTES)
    inbox = RoutedAsRead(log)
    line = dataclasses.replace(
        inbound("line-1", "Add a discount.", CODER), workspace=ASK, kept_here=kept_here
    )

    async def read() -> SessionKind | Failure:
        assert not isinstance(await inbox.accept(line), Failure)
        return await session_kind(log, inbox, CODER)

    return asyncio.run(read())


def test_a_first_line_routed_during_the_read_is_found_in_the_events() -> None:
    # The lines are read before the events, so a run that starts between
    # the two reads is in the events.
    assert kind_of_a_first_line(False) == SessionKind(coding=True, kept_here=False)
    assert kind_of_a_first_line(True) == SessionKind(coding=True, kept_here=True)


def test_a_chat_you_sent_out_is_not_kept_here() -> None:
    log = InMemoryEventLog({}, MAX_RECORD_BYTES)
    inbox = InMemoryInbox(MAX_RECORD_BYTES)

    async def read() -> SessionKind | Failure:
        ran = NewEvent(
            type=RUN_STARTED, v=1, payload={"kept_here": True}, at=AT, run_id="r-1"
        )
        assert await log.append("sess-chat", [ran], 0) == 1
        payload: JsonObject = {"session": "sess-chat", "client": "Made-up"}
        sent = NewEvent(CHAT_SENT_OUT, READ_VERSION[CHAT_SENT_OUT], payload, AT)
        assert await log.append(side_log_id("sess-chat"), [sent], 0) == 1
        return await session_kind(log, inbox, "sess-chat")

    assert asyncio.run(read()) == SessionKind(coding=False, kept_here=False)

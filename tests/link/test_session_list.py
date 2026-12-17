"""`session.list`: every session, newest activity first, a page at a time."""

import asyncio
import dataclasses
from collections.abc import Coroutine
from typing import Any

import pytest

from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.app.link import LinkContext, OwnParts
from lamplighter.app.link.session_list import session_list
from lamplighter.app.link.session_shelf import SessionShelf
from lamplighter.ports import Event, EventLog, Failure, Inbound, Sender, side_log_id
from lamplighter.ports import owner_records as records
from lamplighter.ports.owner_link import Refusal
from tests.link.feeds import save_made
from tests.link.made_events import Log
from tests.link.test_notices import context_of

FIRST, SECOND, THIRD = "a" * 64, "b" * 64, "c" * 64


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


class CountingLog(InMemoryEventLog):
    """A log that counts the streams read, so a test sees what was folded again."""

    def __init__(self) -> None:
        """Start an empty log with no reads counted."""
        super().__init__({}, 200_000)
        self.read_streams: list[str] = []

    async def read(
        self, session_id: str, after_seq: int
    ) -> tuple[Event, ...] | Failure:
        """Count the read, then read."""
        self.read_streams.append(session_id)
        return await super().read(session_id, after_seq)


def bench(log: EventLog) -> LinkContext:
    return dataclasses.replace(context_of(log), own=OwnParts([SessionShelf()]))


def saved(log: EventLog, *events: Event) -> None:
    run(save_made(log, *events))


def listed(context: LinkContext, **asked: Any) -> records.SessionListReturns:
    found = run(session_list(context, records.SessionListParams(**asked)))
    assert isinstance(found, records.SessionListReturns), found
    return found


def ids(found: records.SessionListReturns) -> list[str]:
    return [session.id for session in found.sessions]


def three_chats(log: EventLog) -> Log:
    # Three chats, each begun in turn, then the first spoken to again, so
    # its activity is the newest. One `Log` keeps one clock for all three.
    made = Log()
    for session in (FIRST, SECOND, THIRD):
        made.session = session
        saved(log, made.started())
    made.session = FIRST
    saved(log, made.message("Made-up words."))
    return made


def waiting_row(native_id: str, conversation: str) -> Inbound:
    return Inbound(
        channel="telegram",
        native_id=native_id,
        conversation=conversation,
        sender=Sender(id="owner", verified=True),
        kind="message",
        text="Plan my week.",
        sent_at="2026-12-01T10:00:00.000Z",
        received_at="2026-12-01T10:00:00.000Z",
    )


def test_sessions_come_newest_activity_first_each_with_its_state_now() -> None:
    log = InMemoryEventLog({}, 200_000)
    three_chats(log)
    found = listed(bench(log))
    assert ids(found) == [FIRST, THIRD, SECOND]
    assert {session.state for session in found.sessions} == {"idle"}
    assert (found.next, found.at_pos) == (None, 4)


def test_a_page_ends_where_the_next_begins_with_nothing_twice() -> None:
    log = InMemoryEventLog({}, 200_000)
    three_chats(log)
    context = bench(log)
    first = listed(context, limit=2)
    assert ids(first) == [FIRST, THIRD] and first.next is not None
    rest = listed(context, limit=2, cursor=first.next)
    assert (ids(rest), rest.next) == ([SECOND], None)


def test_helpers_jobs_and_the_service_are_left_out_unless_named() -> None:
    log = InMemoryEventLog({}, 200_000)
    helper = Log(session=SECOND)
    chat = Log(session=FIRST, pos=1)
    parent = {"session_id": FIRST, "run_id": "run-1", "step": 1}
    saved(log, chat.started(), helper.started(channel="sub_run", parent=parent))
    context = bench(log)
    assert ids(listed(context)) == [FIRST]
    assert ids(listed(context, kinds=("helper",))) == [SECOND]


def test_only_the_folder_asked_for_is_listed() -> None:
    log = InMemoryEventLog({}, 200_000)
    three_chats(log)
    assert ids(listed(bench(log), folder="made-up-folder")) == []


def test_a_session_whose_first_messages_wait_is_listed_once() -> None:
    log = InMemoryEventLog({}, 200_000)
    three_chats(log)
    context = bench(log)
    for native_id in ("n1", "n2"):
        run(context.inbox.accept(waiting_row(native_id, "w" * 64)))
    found = listed(context)
    # Its message came after every saved event, so it is the newest.
    assert ids(found) == ["w" * 64, FIRST, THIRD, SECOND]
    assert found.sessions[0].first_words is not None


def test_a_begun_session_with_a_message_waiting_is_listed_once() -> None:
    log = InMemoryEventLog({}, 200_000)
    three_chats(log)
    context = bench(log)
    run(context.inbox.accept(waiting_row("n1", SECOND)))
    assert ids(listed(context)) == [FIRST, THIRD, SECOND]


def test_a_session_is_folded_again_only_once_one_of_its_streams_grows() -> None:
    log = CountingLog()
    made = three_chats(log)
    context = bench(log)
    listed(context)
    log.read_streams.clear()
    listed(context)
    assert log.read_streams == []
    made.session = SECOND
    saved(log, made.mode("ask", None))
    found = listed(context)
    # The side log grew: only its session is read again, both its streams.
    assert sorted(set(log.read_streams)) == sorted({SECOND, side_log_id(SECOND)})
    [second] = [session for session in found.sessions if session.id == SECOND]
    assert second.mode == "ask"


@pytest.mark.parametrize(
    ("asked", "message"),
    [
        ({"limit": 0}, "limit: must be 1 or more."),
        ({"cursor": "no mark here"}, "cursor: not one this service gave."),
        ({"cursor": "|" + FIRST}, "cursor: not one this service gave."),
    ],
)
def test_a_page_that_cannot_be_given_is_refused(
    asked: dict[str, Any], message: str
) -> None:
    log = InMemoryEventLog({}, 200_000)
    found = run(session_list(bench(log), records.SessionListParams(**asked)))
    assert isinstance(found, Refusal) and found.reason == "bad_request", found
    assert found.message.text == message

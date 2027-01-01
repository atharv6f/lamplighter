"""You take a waiting message back, and leave safe mode, through the act runner.

The stores are the real SQLite ones on one file, as the service has them,
so each mark is saved with its `message_taken_back` and the request in one
transaction.
"""

import asyncio
import dataclasses
import hashlib
import sqlite3
from collections.abc import Coroutine, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.in_memory import InMemoryJobLedger
from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteEventLog,
    SqliteInbox,
    SqliteOutbox,
)
from lamplighter.app.link import ACTS, ActRunner, LinkContext, RunnerParts, SignalHub
from lamplighter.app.link.own_parts import OwnParts
from lamplighter.app.link.safe_mode_messages import SafeModeParts, kept_messages
from lamplighter.core import JobSessions, ReplyPlaces
from lamplighter.core.event_types import MESSAGE_TAKEN_BACK, READ_VERSION
from lamplighter.core.link import KEPT_LINE, LEVELS, Challenges
from lamplighter.ports import (
    USER_MESSAGE,
    Accepted,
    Failure,
    FollowUp,
    Inbound,
    InboxEntry,
    NewEvent,
    WorkspaceAsk,
    WorkspaceRequest,
    inbound_event_id,
    side_log_id,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    ServiceResumeParams,
    SessionTakeBackParams,
    Status,
)
from tests.fake_clock import FakeClock
from tests.link.feeds import quiet_feed
from tests.link.no_operations import no_long_work
from tests.link.settings_kit import settings_parts
from tests.run_history import inbound, stop
from tests.sqlite.helpers import opened

LIMIT = 200_000
CHAT = "sess-chat"
OTHER = "sess-other"
CLIENT = "Made-up Mac app"


async def _no_status() -> Status | Failure:
    raise AssertionError("taking a message back reads no status")


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


def item_of(message: Inbound) -> str:
    return inbound_event_id(message.channel, message.native_id)


@dataclass
class Service:
    """The made-up service: its runs going on, its mode, and how it ends."""

    safe: bool = True
    running: set[str] = field(default_factory=set[str])
    clear_fails: bool = False
    cleared: int = 0
    ended: int = 0

    def clear_starts(self) -> Failure | None:
        """Note the count of starts emptied, or fail as a full disk would."""
        if self.clear_fails:
            return Failure("transient", "none", "The made-up disk is full.", "test")
        self.cleared += 1
        return None

    def end(self) -> None:
        """Note the process ended."""
        self.ended += 1

    def parts(self) -> SafeModeParts:
        """Give the parts the handlers read."""
        return SafeModeParts(
            running=lambda session_id: session_id in self.running,
            safe=self.safe,
            clear_starts=self.clear_starts,
            end=self.end,
        )


class StaleInbox:
    """An inbox whose reads give the rows as they were at its first read.

    So a handler reads a row as waiting that a lane has routed since, as
    when the lane runs between the handler's read and the save.
    """

    def __init__(self, inbox: SqliteInbox) -> None:
        self._inbox = inbox
        self._first: tuple[InboxEntry, ...] | None = None

    async def accept(self, inbound: Inbound) -> Accepted | Failure:
        """Save the message in the inbox underneath."""
        return await self._inbox.accept(inbound)

    async def pending(self) -> tuple[InboxEntry, ...] | Failure:
        """Give the rows as the first read gave them."""
        if self._first is None:
            read = await self._inbox.pending()
            if isinstance(read, Failure):
                return read
            self._first = read
        return self._first

    async def mark_routed(
        self, inbox_id: int, session_id: str, seq: int
    ) -> None | Failure:
        """Route the row underneath."""
        return await self._inbox.mark_routed(inbox_id, session_id, seq)

    async def session_of(self, channel: str, native_id: str) -> str | None | Failure:
        """Give the session of the row underneath."""
        return await self._inbox.session_of(channel, native_id)


@dataclass
class Bench:
    """The log, the inbox, the made-up service, and the runner with the link's acts."""

    connection: sqlite3.Connection
    clock: FakeClock
    log: SqliteEventLog
    inbox: SqliteInbox
    service: Service
    asked: list[int]

    def context(self, inbox: SqliteInbox | StaleInbox | None = None) -> LinkContext:
        """Give the link's context, with the service's parts as they are now."""
        hub = SignalHub()
        return LinkContext(
            log=self.log,
            status=_no_status,
            inbox=self.inbox if inbox is None else inbox,
            feed=quiet_feed(self.log),
            signals=hub,
            ahead=lambda: {},
            outbox=SqliteOutbox(self.connection, self.clock, LIMIT),
            places=ReplyPlaces(self.log, JobSessions(InMemoryJobLedger())),
            clock=self.clock,
            settings=settings_parts(),
            operations=no_long_work(hub),
            own=OwnParts([self.service.parts()]),
        )

    def runner(self, inbox: SqliteInbox | StaleInbox | None = None) -> ActRunner:
        """Give a runner over the stores, with the service's parts as they are now."""
        context = self.context(inbox)
        parts = RunnerParts(
            acts=SqliteActStore(self.connection, self.clock, LIMIT),
            challenges=Challenges(self.clock, CountingIds("ch")),
            clock=self.clock,
            safe=self.service.safe,
            reading=lambda: False,
            saved=lambda: None,
            lock=asyncio.Lock(),
            ids=CountingIds("op"),
        )
        return ActRunner(context, parts, ACTS, LEVELS)

    def keep(self, *messages: Inbound) -> None:
        """Save messages in the inbox, as safe mode keeps them."""
        for message in messages:
            assert not isinstance(run(self.inbox.accept(message)), Failure)

    def request(self) -> str:
        """Give a new request id."""
        self.asked[0] += 1
        return f"req-{self.asked[0]}"

    def take_back(
        self,
        session_id: str,
        message: str,
        request_id: str | None = None,
        inbox: StaleInbox | None = None,
    ) -> object:
        """Ask for one message taken back."""
        params = SessionTakeBackParams(
            session=session_id,
            message=message,
            request_id=self.request() if request_id is None else request_id,
        )
        return run(self.runner(inbox).run("session.take_back", params, CLIENT))

    def resume(
        self,
        set_aside: Sequence[str],
        seen: Sequence[str],
        request_id: str | None = None,
    ) -> object:
        """Ask to leave safe mode."""
        params = ServiceResumeParams(
            set_aside=tuple(set_aside),
            seen=tuple(seen),
            request_id=self.request() if request_id is None else request_id,
        )
        return run(self.runner().run("service.resume", params, CLIENT))

    def taken_back(self) -> list[str]:
        """Give the native ids of the rows marked taken back, oldest first."""
        rows = run(self.inbox.pending())
        assert not isinstance(rows, Failure), rows
        return [row.inbound.native_id for row in rows if row.taken_back]

    def side_events(self, session_id: str) -> list[JsonObject]:
        """Give the payload of each `message_taken_back` in the session's side log."""
        found = run(self.log.read(side_log_id(session_id), 0))
        assert not isinstance(found, Failure), found
        return [e.payload for e in found if e.type == MESSAGE_TAKEN_BACK]

    def head(self) -> int:
        """Give the newest place in the log."""
        found = run(self.log.head())
        assert not isinstance(found, Failure), found
        return found


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    connection = opened(tmp_path / "state.db")
    clock = FakeClock()
    log = SqliteEventLog(connection, {}, LIMIT)
    inbox = SqliteInbox(connection, LIMIT)
    return Bench(connection, clock, log, inbox, Service(), [0])


def _refused(found: object, reason: str) -> Refusal:
    assert isinstance(found, Refusal), found
    assert found.reason == reason, found
    return found


FIRST = inbound("n1", "Book a table for two", session=CHAT)
SECOND = inbound("n2", "Water the plants", session=CHAT)
ELSEWHERE = inbound("n3", "Plan the trip", session=OTHER)


# Taking one message back.


def test_a_kept_message_is_marked_and_its_session_says_so(bench: Bench) -> None:
    bench.keep(FIRST, SECOND)
    answer = bench.take_back(CHAT, item_of(FIRST))
    assert answer == {"at_pos": bench.head()}
    assert bench.taken_back() == ["n1"]
    assert bench.side_events(CHAT) == [
        {
            "session": CHAT,
            "message": item_of(FIRST),
            "channel": "terminal",
            "native_id": "n1",
            "sent_at": FIRST.sent_at,
            "text_hash": hashlib.sha256(FIRST.text.encode()).hexdigest(),
        }
    ]


def test_a_repeat_gives_the_first_answer_and_saves_nothing_more(bench: Bench) -> None:
    bench.keep(FIRST)
    first = bench.take_back(CHAT, item_of(FIRST), request_id="req-once")
    again = bench.take_back(CHAT, item_of(FIRST), request_id="req-once")
    assert first == again
    assert len(bench.side_events(CHAT)) == 1


@pytest.mark.parametrize(
    ("session_id", "message"),
    [
        (OTHER, item_of(FIRST)),
        (CHAT, item_of(ELSEWHERE)),
        (CHAT, "terminal:unknown"),
    ],
)
def test_a_message_that_is_not_that_session_s_waiting_one_is_no_such(
    bench: Bench, session_id: str, message: str
) -> None:
    bench.keep(FIRST, ELSEWHERE)
    _refused(bench.take_back(session_id, message), "no_such")
    assert bench.taken_back() == []


def test_a_message_taken_back_already_or_a_stop_is_no_such(bench: Bench) -> None:
    halt = stop("s1", session=CHAT)
    bench.keep(FIRST, halt)
    bench.take_back(CHAT, item_of(FIRST))
    _refused(bench.take_back(CHAT, item_of(FIRST)), "no_such")
    _refused(bench.take_back(CHAT, item_of(halt)), "no_such")
    assert len(bench.side_events(CHAT)) == 1


def test_a_message_sent_while_a_run_works_is_taken_back(bench: Bench) -> None:
    bench.keep(FIRST)
    bench.service.running.add(CHAT)
    bench.take_back(CHAT, item_of(FIRST))
    assert bench.taken_back() == ["n1"] and len(bench.side_events(CHAT)) == 1


@pytest.mark.parametrize(
    "message",
    [
        dataclasses.replace(FIRST, replaces="mac:n0"),
        dataclasses.replace(
            FIRST,
            workspace=WorkspaceAsk(
                "ws-1",
                WorkspaceRequest(
                    "notes-app", None, None, "code", None, False, True, None
                ),
            ),
        ),
    ],
)
def test_one_that_the_run_acts_on_before_it_saves_it_is_refused(
    bench: Bench, message: Inbound
) -> None:
    bench.keep(message)
    bench.service.running.add(CHAT)
    _refused(bench.take_back(CHAT, item_of(message)), "already_running")
    assert bench.taken_back() == [] and bench.side_events(CHAT) == []


def test_a_message_a_run_saved_first_is_already_running(bench: Bench) -> None:
    # A lane saved the message and has not yet marked its row routed.
    bench.keep(FIRST)
    saved = NewEvent(
        USER_MESSAGE,
        READ_VERSION[USER_MESSAGE],
        {"text": FIRST.text, "outside": False},
        FIRST.sent_at,
        event_id=item_of(FIRST),
    )
    assert not isinstance(run(bench.log.append(CHAT, [saved], 0)), Failure)
    _refused(bench.take_back(CHAT, item_of(FIRST)), "already_running")
    assert bench.taken_back() == [] and bench.side_events(CHAT) == []


def test_a_row_a_lane_routed_after_the_read_is_already_running(
    bench: Bench,
) -> None:
    bench.keep(FIRST)
    stale = StaleInbox(bench.inbox)
    assert not isinstance(run(stale.pending()), Failure)
    rows = run(bench.inbox.pending())
    assert not isinstance(rows, Failure), rows
    assert run(bench.inbox.mark_routed(rows[0].inbox_id, CHAT, 1)) is None
    _refused(bench.take_back(CHAT, item_of(FIRST), inbox=stale), "already_running")
    assert bench.side_events(CHAT) == []


# Leaving safe mode.


def test_leaving_takes_back_what_you_set_aside_then_ends(bench: Bench) -> None:
    bench.keep(FIRST, SECOND, ELSEWHERE)
    seen = [item_of(FIRST), item_of(SECOND), item_of(ELSEWHERE)]
    answer = bench.resume([item_of(FIRST), item_of(ELSEWHERE)], seen)
    assert answer == {"at_pos": bench.head()}
    assert bench.taken_back() == ["n1", "n3"]
    assert [e["native_id"] for e in bench.side_events(CHAT)] == ["n1"]
    assert [e["native_id"] for e in bench.side_events(OTHER)] == ["n3"]
    assert (bench.service.cleared, bench.service.ended) == (1, 1)


def test_leaving_with_nothing_set_aside_runs_everything(bench: Bench) -> None:
    bench.keep(FIRST)
    assert bench.resume([], [item_of(FIRST)]) == {"at_pos": bench.head()}
    assert bench.taken_back() == []
    assert (bench.service.cleared, bench.service.ended) == (1, 1)


def test_a_message_you_were_not_shown_stops_the_leaving(bench: Bench) -> None:
    bench.keep(FIRST, SECOND)
    _refused(bench.resume([], [item_of(FIRST)]), "changed_since_shown")
    assert bench.taken_back() == []
    assert (bench.service.cleared, bench.service.ended) == (0, 0)


def test_a_message_set_aside_that_was_not_shown_is_a_bad_request(
    bench: Bench,
) -> None:
    bench.keep(FIRST)
    _refused(bench.resume([item_of(SECOND)], [item_of(FIRST)]), "bad_request")
    assert bench.service.ended == 0


def test_a_message_set_aside_that_no_longer_waits_is_passed_over(
    bench: Bench,
) -> None:
    bench.keep(FIRST, SECOND)
    bench.take_back(CHAT, item_of(FIRST))
    seen = [item_of(FIRST), item_of(SECOND)]
    assert bench.resume([item_of(FIRST)], seen) == {"at_pos": bench.head()}
    assert len(bench.side_events(CHAT)) == 1
    assert bench.service.ended == 1


def test_out_of_safe_mode_there_is_nothing_to_leave(bench: Bench) -> None:
    bench.service.safe = False
    bench.keep(FIRST)
    _refused(bench.resume([], [item_of(FIRST)]), "not_in_safe_mode")
    assert bench.service.ended == 0


def test_a_count_that_cannot_be_emptied_answers_and_stays(bench: Bench) -> None:
    bench.keep(FIRST)
    bench.service.clear_fails = True
    seen = [item_of(FIRST)]
    assert bench.resume([item_of(FIRST)], seen) == {"at_pos": bench.head()}
    assert bench.taken_back() == ["n1"]
    assert bench.service.ended == 0


def test_a_repeat_in_safe_mode_finishes_the_leaving(bench: Bench) -> None:
    # The first call saved the marks, and a kill came before the end.
    bench.keep(FIRST)
    bench.service.clear_fails = True
    bench.resume([item_of(FIRST)], [item_of(FIRST)], request_id="req-leave")
    bench.service.clear_fails = False
    answer = bench.resume([item_of(FIRST)], [item_of(FIRST)], request_id="req-leave")
    assert answer == {"at_pos": bench.head()}
    assert (bench.service.cleared, bench.service.ended) == (1, 1)
    assert len(bench.side_events(CHAT)) == 1


def test_a_repeat_after_the_restart_gives_the_answer_alone(bench: Bench) -> None:
    bench.keep(FIRST)
    bench.resume([item_of(FIRST)], [item_of(FIRST)], request_id="req-leave")
    bench.service.safe = False
    answer = bench.resume([item_of(FIRST)], [item_of(FIRST)], request_id="req-leave")
    assert answer == {"at_pos": bench.head()}
    assert (bench.service.cleared, bench.service.ended) == (1, 1)


# The attention list.


def test_each_message_safe_mode_keeps_needs_you_until_taken_back(
    bench: Bench,
) -> None:
    bench.keep(FIRST, stop("s1", session=CHAT), ELSEWHERE)
    bench.take_back(OTHER, item_of(ELSEWHERE))
    entries = run(kept_messages(bench.context()))
    assert entries == (
        records.AttentionEntry(
            id=f"kept_message:{item_of(FIRST)}",
            kind="kept_message",
            since=FIRST.received_at,
            line=records.MarkedText(
                text=KEPT_LINE, source="harness", unseen=(), cut=False
            ),
            session=CHAT,
        ),
    )


def test_out_of_safe_mode_no_message_is_kept(bench: Bench) -> None:
    bench.service.safe = False
    bench.keep(FIRST)
    assert run(kept_messages(bench.context())) == ()


def test_a_link_with_no_parts_of_its_own_keeps_none(bench: Bench) -> None:
    bench.keep(FIRST)
    context = dataclasses.replace(bench.context(), own=OwnParts())
    assert run(kept_messages(context)) == ()


def test_the_line_that_starts_a_job_s_follow_up_is_no_message_kept(
    bench: Bench,
) -> None:
    bench.keep(dataclasses.replace(FIRST, channel="jobs", follow_up=FollowUp((3,))))
    assert run(kept_messages(bench.context())) == ()

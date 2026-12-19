"""Which sessions are jobs' runs, and where one sends before it has events."""

import asyncio
import dataclasses
from collections.abc import Coroutine
from typing import Any

from lamplighter.adapters.in_memory import InMemoryEventLog, InMemoryJobLedger
from lamplighter.core import UPCASTERS, JobSessions, ReplyPlaces
from lamplighter.ports import Failure, OccurrenceRow
from tests.test_job_runs import SESSION
from tests.test_job_runs import row_of as job_row


class CountedLedger(InMemoryJobLedger):
    """A ledger that counts the times it is asked for a session's row."""

    def __init__(self) -> None:
        super().__init__()
        self.asked = 0

    async def of_session(self, session_id: str) -> OccurrenceRow | None | Failure:
        self.asked += 1
        return await super().of_session(session_id)


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


def test_each_session_s_row_or_its_absence_is_read_once() -> None:
    ledger = CountedLedger()
    row = job_row()
    assert run(ledger.record_tick((row,), {}, ())) is None
    sessions = JobSessions(ledger)
    assert run(sessions.row_of(SESSION)) == row
    assert run(sessions.row_of(SESSION)) == row
    assert run(sessions.row_of("sess-plain")) is None
    assert run(sessions.row_of("sess-plain")) is None
    assert ledger.asked == 2


def test_a_failed_read_is_not_kept() -> None:
    ledger = CountedLedger()
    sessions = JobSessions(ledger)
    ledger.fail_next = Failure(
        kind="unavailable", effect="none", message="x", source="test"
    )
    assert isinstance(run(sessions.row_of(SESSION)), Failure)
    assert run(sessions.row_of(SESSION)) is None
    assert ledger.asked == 2


def test_a_job_s_session_with_no_events_sends_where_its_job_says() -> None:
    ledger = InMemoryJobLedger()
    row = dataclasses.replace(job_row(), deliver_to="terminal")
    assert run(ledger.record_tick((row,), {}, ())) is None
    channels = ReplyPlaces(InMemoryEventLog(UPCASTERS, 4_194_304), JobSessions(ledger))
    # A private job's results stay on the Mac, which shows a terminal's chats.
    assert run(channels.channel_of(SESSION)) == "mac"
    # Any other session with no events has no channel yet.
    assert run(channels.channel_of("sess-plain")) is None

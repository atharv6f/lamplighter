"""The parts of the link's context for messages to you, on a test's own log."""

from dataclasses import dataclass

from lamplighter.adapters.in_memory import InMemoryJobLedger, InMemoryOutbox
from lamplighter.core import JobSessions, ReplyPlaces
from lamplighter.ports import EventLog, Outbox
from tests.fake_clock import FakeClock

# The in-memory outbox's limit on one saved message.
MOST_BYTES = 200_000


@dataclass(frozen=True)
class OutboxParts:
    """An outbox, the places of the sessions on `log`, and the clock."""

    outbox: Outbox
    places: ReplyPlaces
    clock: FakeClock


def outbox_parts(log: EventLog, clock: FakeClock | None = None) -> OutboxParts:
    """Give an empty in-memory outbox, and the places of the sessions on `log`."""
    clock = FakeClock() if clock is None else clock
    places = ReplyPlaces(log, JobSessions(InMemoryJobLedger()))
    return OutboxParts(InMemoryOutbox(clock, MOST_BYTES), places, clock)

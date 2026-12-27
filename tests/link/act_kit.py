"""A link context holding capabilities' parts, its act runner, and answer checks."""

import asyncio
import dataclasses
from collections.abc import Coroutine
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.in_memory import InMemoryEventLog
from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteInbox,
    SqliteOperationStore,
)
from lamplighter.app.link import (
    ACTS,
    MARKS,
    ActRunner,
    LinkContext,
    LongWork,
    OwnParts,
    RunnerParts,
    SignalHub,
)
from lamplighter.app.link.marks import marks_of
from lamplighter.core.link import LEVELS, Challenges
from lamplighter.ports import EventLog, Failure
from lamplighter.ports.owner_link import Refusal
from lamplighter.ports.owner_records import (
    CollectionName,
    Confirm,
    PresenceProof,
    Status,
)
from tests.fake_clock import FakeClock
from tests.link.feeds import quiet_feed
from tests.link.outbox_parts import outbox_parts
from tests.link.settings_kit import settings_parts
from tests.sqlite.helpers import opened

LIMIT = 200_000
CLIENT = "Made-up Mac app"


async def _no_status() -> Status | Failure:
    raise AssertionError("a capability's call read the status")


@dataclass
class Linked:
    """The link's context on in-memory stores, and the runner of the link's acts."""

    context: LinkContext
    runner: ActRunner

    def mark(self, collection: CollectionName) -> str:
        """Give the mark of `collection` now."""
        marks = run(marks_of(self.context, [collection]))
        assert not isinstance(marks, Failure), marks
        return marks[collection]

    def act(self, call: str, params: object) -> object:
        """Run the act `call` with `params`, as the client asks it."""
        return run(self.runner.run(call, params, CLIENT))


def linked(
    folder: Path, clock: FakeClock, *parts: object, log: EventLog | None = None
) -> Linked:
    """Give a link holding `parts`, whose acts are remembered in `folder`.

    Its log is `log`, or a new empty one.
    """
    log = InMemoryEventLog({}, LIMIT) if log is None else log
    hub = SignalHub()
    # Long work's rows are saved with the act that starts it, so both
    # stores share one database.
    connection = opened(folder / "state.db")
    context = LinkContext(
        log=log,
        status=_no_status,
        # On the acts' database, as the service has it, so an act's rows
        # for the inbox are read back from it.
        inbox=SqliteInbox(connection, LIMIT),
        feed=quiet_feed(log),
        signals=hub,
        ahead=lambda: {},
        **vars(outbox_parts(log, clock)),
        settings=settings_parts(),
        operations=LongWork(SqliteOperationStore(connection, LIMIT), clock, hub),
        marks=MARKS,
        own=OwnParts(parts),
    )
    runner_parts = RunnerParts(
        acts=SqliteActStore(connection, clock, LIMIT),
        challenges=Challenges(clock, CountingIds("ch")),
        clock=clock,
        safe=False,
        reading=lambda: False,
        saved=lambda: None,
        lock=asyncio.Lock(),
        ids=CountingIds("op"),
    )
    return Linked(context, ActRunner(context, runner_parts, ACTS, LEVELS))


def run[T](call: Coroutine[Any, Any, T]) -> T:
    """Run `call` to its end."""
    return asyncio.run(call)


def refused(found: object, reason: str) -> Refusal:
    """Check `found` is a refusal for `reason`, and give it."""
    assert isinstance(found, Refusal), found
    assert found.reason == reason, found
    return found


def asked(found: object, level: str) -> tuple[Confirm, list[tuple[str, str]]]:
    """Check `found` asks for a yes of `level`; give the answer to send, and lines."""
    challenge = refused(found, "confirmation_needed").challenge
    assert challenge is not None and challenge.level == level, challenge
    lines = [(line.text, line.source) for line in challenge.statement]
    return Confirm(challenge=challenge.id, proof=None), lines


def present(confirm: Confirm) -> Confirm:
    """Give the answer with your presence as its proof."""
    return dataclasses.replace(confirm, proof=PresenceProof(by="touch_id"))

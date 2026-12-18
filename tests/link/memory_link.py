"""A link context over in-memory stores with your facts, for the tests of `memory`."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.in_memory import InMemoryEventLog, InMemoryInbox
from lamplighter.adapters.in_memory.memory_store import InMemoryMemoryStore
from lamplighter.adapters.sqlite import SqliteActStore
from lamplighter.app.link import (
    ACTS,
    ATTENTION,
    MARKS,
    ActRunner,
    LinkContext,
    OwnParts,
    RunnerParts,
    SignalHub,
)
from lamplighter.app.link.wire_memory import MemoryParts
from lamplighter.core.link import LEVELS, Challenges, FactUses
from lamplighter.ports import Failure, JsonObject, MemoryItem, SavedAct
from lamplighter.ports.owner_records import Status
from tests.fake_clock import FakeClock
from tests.link.feeds import quiet_feed
from tests.link.no_operations import no_long_work
from tests.link.outbox_parts import outbox_parts
from tests.link.settings_kit import settings_parts
from tests.sqlite.helpers import opened

LIMIT = 200_000


async def _no_status() -> Status | Failure:
    raise AssertionError("memory reads no status")


def _no_secret(text: str) -> str | None:
    del text
    return None


@dataclass
class MemoryBench:
    """The context, its facts, its log, and each line recorded in `changes.jsonl`."""

    context: LinkContext
    store: InMemoryMemoryStore
    log: InMemoryEventLog
    clock: FakeClock
    recorded: list[JsonObject] = field(default_factory=list[JsonObject])


class NoteFails(SqliteActStore):
    """The SQLite act store, whose next note a test can make fail."""

    fail_next = False

    async def note(self, act: SavedAct) -> int | Failure:
        """Fail once when asked, as a kill after the write would leave it."""
        if self.fail_next:
            self.fail_next = False
            return Failure(
                kind="unavailable", effect="none", message="made up", source="t"
            )
        return await super().note(act)


def runner_on(bench: MemoryBench, acts: NoteFails) -> ActRunner:
    """Give the act runner of the link's acts, on the bench's context and `acts`."""
    parts = RunnerParts(
        acts=acts,
        challenges=Challenges(bench.clock, CountingIds("ch")),
        clock=bench.clock,
        safe=False,
        reading=lambda: False,
        saved=lambda: None,
        lock=asyncio.Lock(),
        ids=CountingIds("op"),
    )
    return ActRunner(bench.context, parts, ACTS, LEVELS)


def acts_in(folder: Path, bench: MemoryBench) -> NoteFails:
    """Give an act store in a file of `folder`, on the bench's clock."""
    return NoteFails(opened(folder / "acts.db"), bench.clock, LIMIT)


def memory_bench(
    *items: MemoryItem,
    store: InMemoryMemoryStore | None = None,
    looks_secret: Callable[[str], str | None] = _no_secret,
) -> MemoryBench:
    """Give a context whose memory holds these items, and nothing else saved.

    `store` is the in-memory store to use, or one of its kind a test made.
    `looks_secret` is the secret rule, which finds none unless a test gives one.
    """
    store = InMemoryMemoryStore() if store is None else store
    for each in items:
        store.by_id[each.id] = each
    log = InMemoryEventLog({}, LIMIT)
    clock = FakeClock()
    recorded: list[JsonObject] = []

    def record(line: JsonObject) -> None | Failure:
        recorded.append(line)
        return None

    parts = MemoryParts(
        store=store, record=record, looks_secret=looks_secret, uses=FactUses(log)
    )
    hub = SignalHub()
    messages = outbox_parts(log, clock)
    context = LinkContext(
        log=log,
        status=_no_status,
        inbox=InMemoryInbox(LIMIT),
        feed=quiet_feed(log),
        signals=hub,
        ahead=lambda: {},
        outbox=messages.outbox,
        places=messages.places,
        clock=clock,
        settings=settings_parts(),
        operations=no_long_work(hub),
        marks=MARKS,
        attention=ATTENTION,
        own=OwnParts([parts]),
    )
    return MemoryBench(context, store, log, clock, recorded)

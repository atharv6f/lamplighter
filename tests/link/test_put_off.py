"""You put off what needs you until later, through the act runner.

The stores are the real SQLite ones on one file, as the service has them.
"""

import asyncio
from collections.abc import Coroutine
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.in_memory import InMemoryInbox, InMemoryJobLedger
from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteEventLog,
    SqliteOutbox,
    SqlitePutOffStore,
)
from lamplighter.app.link import ACTS, ActRunner, LinkContext, RunnerParts, SignalHub
from lamplighter.app.link.attention import PutOffParts, attention_list
from lamplighter.app.link.own_parts import OwnParts
from lamplighter.core import JobSessions, ReplyPlaces
from lamplighter.core.link import LEVELS, Challenges
from lamplighter.ports import Failure
from lamplighter.ports.owner_records import (
    AttentionBringBackParams,
    AttentionEntry,
    AttentionListParams,
    AttentionListReturns,
    AttentionPutOffParams,
    ErrorData,
    MarkedText,
    Status,
)
from tests.fake_clock import FakeClock
from tests.link.feeds import quiet_feed
from tests.link.no_operations import no_long_work
from tests.link.settings_kit import settings_parts
from tests.sqlite.helpers import opened

LIMIT = 200_000
LINE = MarkedText(text="Made-up line.", source="harness", unseen=(), cut=False)
# The bench's clock starts on 26 November 2026.
TOMORROW = "2026-11-27T09:00:00.000Z"


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


async def _no_status() -> Status | Failure:
    raise AssertionError("the attention list reads no status")


@dataclass
class Bench:
    """The runner with the link's own acts, and the entries a source gives."""

    clock: FakeClock
    runner: ActRunner
    context: LinkContext
    entries: list[AttentionEntry]
    asked: int = 0

    def put_off(self, entry: str, until: str = TOMORROW) -> object:
        """Put an entry off under a new request id."""
        self.asked += 1
        params = AttentionPutOffParams(
            entry=entry, until=until, request_id=f"req-{self.asked}"
        )
        return run(self.runner.run("attention.put_off", params, "Made-up Mac app"))

    def bring_back(self, entry: str) -> object:
        """Bring an entry back under a new request id."""
        self.asked += 1
        params = AttentionBringBackParams(entry=entry, request_id=f"req-{self.asked}")
        return run(self.runner.run("attention.bring_back", params, "Made-up Mac app"))

    def listed(self) -> AttentionListReturns:
        """Read the list as a client does."""
        found = run(attention_list(self.context, AttentionListParams()))
        assert isinstance(found, AttentionListReturns), found
        return found

    def until(self) -> dict[str, str | None]:
        """Give each entry's time to be back."""
        return {entry.id: entry.put_off_until for entry in self.listed().entries}


def _entry(entry_id: str, since: str) -> AttentionEntry:
    return AttentionEntry(id=entry_id, kind="failed_run", since=since, line=LINE)


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    connection = opened(tmp_path / "state.db")
    clock = FakeClock()
    log = SqliteEventLog(connection, {}, LIMIT)
    hub = SignalHub()
    entries = [
        _entry("failed_run:r1", "2026-11-25T09:00:00.000Z"),
        _entry("failed_run:r2", "2026-11-25T10:00:00.000Z"),
    ]

    async def source(context: LinkContext) -> tuple[AttentionEntry, ...]:
        del context
        return tuple(entries)

    context = LinkContext(
        log=log,
        status=_no_status,
        inbox=InMemoryInbox(LIMIT),
        feed=quiet_feed(log),
        signals=hub,
        ahead=lambda: {},
        outbox=SqliteOutbox(connection, clock, LIMIT),
        places=ReplyPlaces(log, JobSessions(InMemoryJobLedger())),
        clock=clock,
        settings=settings_parts(),
        operations=no_long_work(hub),
        own=OwnParts([PutOffParts(store=SqlitePutOffStore(connection))]),
        attention=(source,),
    )
    parts = RunnerParts(
        acts=SqliteActStore(connection, clock, LIMIT),
        challenges=Challenges(clock, CountingIds("ch")),
        clock=clock,
        safe=False,
        reading=lambda: False,
        saved=lambda: None,
        lock=asyncio.Lock(),
        ids=CountingIds("op"),
    )
    return Bench(clock, ActRunner(context, parts, ACTS, LEVELS), context, entries)


def test_what_you_put_off_stays_in_the_list_with_its_time(bench: Bench) -> None:
    before = bench.listed().rev
    assert isinstance(bench.put_off("failed_run:r1"), dict)
    assert bench.until() == {"failed_run:r1": TOMORROW, "failed_run:r2": None}
    # A client reads the list again only when its mark moves.
    assert bench.listed().rev != before


def test_a_time_in_another_iso_form_is_kept_in_the_saved_one(bench: Bench) -> None:
    bench.put_off("failed_run:r1", "2026-11-27T10:00:00+01:00")
    assert bench.until()["failed_run:r1"] == TOMORROW


def test_it_is_back_at_its_time_and_the_mark_moves(bench: Bench) -> None:
    before = bench.listed().rev
    bench.put_off("failed_run:r1")
    away = bench.listed().rev
    run(bench.clock.sleep(2 * 24 * 60 * 60))
    assert bench.until() == {"failed_run:r1": None, "failed_run:r2": None}
    assert bench.listed().rev == before != away


def test_you_bring_it_back_sooner(bench: Bench) -> None:
    bench.put_off("failed_run:r1")
    assert isinstance(bench.bring_back("failed_run:r1"), dict)
    assert bench.until() == {"failed_run:r1": None, "failed_run:r2": None}


def test_the_same_thing_happening_again_is_not_put_off(bench: Bench) -> None:
    bench.put_off("failed_run:r1")
    bench.entries[0] = replace(bench.entries[0], since="2026-11-26T07:00:00.000Z")
    assert bench.until()["failed_run:r1"] is None


@pytest.mark.parametrize(
    "until", ["2026-11-25T09:00:00.000Z", "2026-11-27T09:00:00", "tomorrow", ""]
)
def test_a_time_not_to_come_is_refused(bench: Bench, until: str) -> None:
    refused = bench.put_off("failed_run:r1", until)
    assert isinstance(refused, ErrorData), refused
    assert refused.reason == "bad_request"
    assert bench.until()["failed_run:r1"] is None


def test_an_id_that_nothing_has_is_refused(bench: Bench) -> None:
    for refused in (bench.put_off("failed_run:gone"), bench.bring_back("gone")):
        assert isinstance(refused, ErrorData), refused
        assert refused.reason == "no_such"

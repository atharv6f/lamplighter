"""The link's sweep: which request ids and ended work go, and when it runs."""

import asyncio
import sqlite3
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import pytest

from lamplighter.adapters.sqlite import SqliteActStore, SqliteOperationStore
from lamplighter.app.link import LinkSweep, SweepParts
from lamplighter.ports import (
    ActChange,
    ActStore,
    Failure,
    OperationEnd,
    OperationStart,
    SavedAct,
    utc_text,
)
from tests.fake_clock import START, FakeClock
from tests.sqlite.helpers import opened

LIMIT = 20_000
MADE_UP_FAILURE = Failure(
    kind="unavailable", effect="none", message="made up", source="test"
)


class CountedDrops:
    """An act store that counts its drops, and can make them fail."""

    def __init__(self, inner: ActStore) -> None:
        self.inner = inner
        self.drops = 0
        self.failing = False

    async def save(self, act: SavedAct | None, change: ActChange) -> int | Failure:
        return await self.inner.save(act, change)

    async def note(self, act: SavedAct) -> int | Failure:
        return await self.inner.note(act)

    async def find(self, request_id: str) -> SavedAct | None | Failure:
        return await self.inner.find(request_id)

    async def drop_before(self, at: str) -> int | Failure:
        self.drops += 1
        if self.failing:
            return MADE_UP_FAILURE
        return await self.inner.drop_before(at)


@dataclass
class Bench:
    connection: sqlite3.Connection
    clock: FakeClock
    acts: CountedDrops
    operations: SqliteOperationStore
    sweep: LinkSweep

    def run(self) -> Failure | None:
        return asyncio.run(self.sweep(self.clock.seconds))

    def saved_act(self, request_id: str, before: timedelta) -> None:
        act = SavedAct(
            request_id=request_id,
            call="delivery.shown",
            args_hash="0" * 64,
            result={"result": {}},
            saved_at=utc_text(START - before),
        )
        assert isinstance(asyncio.run(self.acts.save(act, ActChange())), int)

    def ended_work(self, operation_id: str, before: timedelta | None) -> None:
        # Ended `before` now, or still running when None.
        start = OperationStart(
            operation_id=operation_id,
            started_by="memory.test",
            started_at=utc_text(START - timedelta(days=30)),
            params={},
        )
        saved = asyncio.run(self.acts.save(None, ActChange(operations=(start,))))
        assert isinstance(saved, int)
        if before is not None:
            ending = OperationEnd(state="done", at=utc_text(START - before))
            assert asyncio.run(self.operations.end(operation_id, ending)) is None

    def acts_kept(self) -> list[str]:
        rows = self.connection.execute("SELECT request_id FROM act_requests")
        return sorted(row[0] for row in rows)

    def work_kept(self) -> list[str]:
        rows = self.connection.execute("SELECT operation_id FROM operations")
        return sorted(row[0] for row in rows)


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    connection = opened(tmp_path / "state.db")
    clock = FakeClock()
    acts = CountedDrops(SqliteActStore(connection, clock, LIMIT))
    operations = SqliteOperationStore(connection, LIMIT)
    sweep = LinkSweep(SweepParts(acts=acts, operations=operations, clock=clock))
    return Bench(connection, clock, acts, operations, sweep)


def test_a_request_id_of_49_hours_goes_and_one_of_47_stays(bench: Bench) -> None:
    bench.saved_act("r-old", timedelta(hours=49))
    bench.saved_act("r-new", timedelta(hours=47))
    assert bench.run() is None
    assert bench.acts_kept() == ["r-new"]


def test_work_ended_8_days_ago_goes_and_6_days_or_running_stays(bench: Bench) -> None:
    bench.ended_work("op-old", timedelta(days=8))
    bench.ended_work("op-new", timedelta(days=6))
    bench.ended_work("op-running", None)
    assert bench.run() is None
    assert bench.work_kept() == ["op-new", "op-running"]


def test_it_sweeps_once_a_utc_day(bench: Bench) -> None:
    assert bench.run() is None
    bench.clock.wall += timedelta(hours=16)
    assert bench.run() is None
    assert bench.acts.drops == 1
    # START is 07:35 UTC: seventeen hours on is the next UTC day.
    bench.clock.wall += timedelta(hours=1)
    assert bench.run() is None
    assert bench.acts.drops == 2


def test_a_failed_sweep_gives_its_failure_and_runs_again(bench: Bench) -> None:
    bench.acts.failing = True
    assert bench.run() == MADE_UP_FAILURE
    bench.acts.failing = False
    bench.saved_act("r-old", timedelta(hours=49))
    assert bench.run() is None
    assert (bench.acts.drops, bench.acts_kept()) == (2, [])

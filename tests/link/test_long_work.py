"""Long work on the link: its start with an act, its progress, its cancel and its end.

A made-up act borrows the name of a real call that starts long work, so
the contract's row gives its confirmation value and its result's shape.
The stores are the real SQLite ones, so the row and the act are seen
saved together.
"""

import asyncio
import sqlite3
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any, cast

import pytest

from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.in_memory import InMemoryInbox
from lamplighter.adapters.sqlite import (
    SqliteActStore,
    SqliteEventLog,
    SqliteOperationStore,
)
from lamplighter.app.link import (
    PROGRESS_EVERY_S,
    ActRow,
    ActRunner,
    LinkContext,
    LongWork,
    Plan,
    Progress,
    RunnerParts,
    SignalHub,
    Started,
)
from lamplighter.app.link.long_work import CUT_OFF
from lamplighter.app.link.operations import (
    ACTS,
    operation_get,
    operation_list,
)
from lamplighter.core.link import LEVELS, Challenges
from lamplighter.ports import (
    ActChange,
    ActStore,
    Failure,
    OperationEnd,
    OperationRow,
    OperationStore,
    SavedAct,
    owner_wire,
)
from lamplighter.ports import owner_records as records
from lamplighter.ports.json_value import JsonObject, JsonValue
from lamplighter.ports.owner_link import Refusal, refusal
from tests.fake_clock import FakeClock
from tests.link.feeds import quiet_feed
from tests.link.outbox_parts import outbox_parts
from tests.link.settings_kit import settings_parts
from tests.sqlite.helpers import opened

LIMIT = 20_000
# Every wait for a task is bounded, so a lost end fails the test.
WAIT_S = 5.0
MADE_UP_FAILURE = Failure(
    kind="unavailable", effect="none", message="made up", source="test"
)
STARTS = "check.try"


class TellingHub(SignalHub):
    """A hub that keeps each piece of work and each collection it was told of."""

    def __init__(self) -> None:
        super().__init__()
        self.moved: list[str] = []
        self.collections: list[str] = []

    def operation_moved(self, operation_id: str) -> None:
        self.moved.append(operation_id)
        super().operation_moved(operation_id)

    def collections_changed(self, names: Collection[records.CollectionName]) -> None:
        self.collections.extend(names)
        super().collections_changed(names)


class FailingProgress:
    """An operation store whose saves of progress fail."""

    def __init__(self, inner: OperationStore) -> None:
        self._inner = inner

    async def get(self, operation_id: str) -> OperationRow | None | Failure:
        return await self._inner.get(operation_id)

    async def all(self) -> tuple[OperationRow, ...] | Failure:
        return await self._inner.all()

    async def progress(
        self, operation_id: str, done: int | None, of: int | None, line: str | None
    ) -> None | Failure:
        return MADE_UP_FAILURE

    async def end(self, operation_id: str, ending: OperationEnd) -> None | Failure:
        return await self._inner.end(operation_id, ending)

    async def fail_running(self, at: str) -> int | Failure:
        return await self._inner.fail_running(at)

    async def drop_ended_before(self, at: str) -> int | Failure:
        return await self._inner.drop_ended_before(at)


class FailingFirstEnd(FailingProgress):
    """An operation store whose first save of an end fails."""

    def __init__(self, inner: OperationStore) -> None:
        super().__init__(inner)
        self.ends_failed = 0

    async def progress(
        self, operation_id: str, done: int | None, of: int | None, line: str | None
    ) -> None | Failure:
        return await self._inner.progress(operation_id, done, of, line)

    async def end(self, operation_id: str, ending: OperationEnd) -> None | Failure:
        if self.ends_failed == 0:
            self.ends_failed = 1
            return MADE_UP_FAILURE
        return await self._inner.end(operation_id, ending)


class FailingSave:
    """An act store whose saves fail, as a full disk's would."""

    def __init__(self, inner: ActStore) -> None:
        self._inner = inner

    async def save(self, act: SavedAct | None, change: ActChange) -> int | Failure:
        return MADE_UP_FAILURE

    async def note(self, act: SavedAct) -> int | Failure:
        return await self._inner.note(act)

    async def find(self, request_id: str) -> SavedAct | None | Failure:
        return await self._inner.find(request_id)

    async def drop_before(self, at: str) -> int | Failure:
        return await self._inner.drop_before(at)


# A test's own piece of work: given the progress object, it does what the
# test scripts and gives what it gives.
type Script = Callable[[Progress], Awaitable[JsonValue | Refusal | Failure]]


@dataclass
class Bench:
    """A runner whose made-up act starts the work the test gives it."""

    connection: sqlite3.Connection
    clock: FakeClock
    hub: TellingHub
    context: LinkContext
    runner: ActRunner
    store: OperationStore
    scripts: list[Script] = field(default_factory=list[Script])

    @property
    def work(self) -> LongWork:
        return self.context.operations

    async def act(
        self, call: str, **params: JsonValue
    ) -> JsonObject | Refusal | Failure:
        record = owner_wire.read_request(records.CALLS[call].params, params)
        assert not isinstance(record, owner_wire.Unfit), record
        return await self.runner.run(call, record, "test")

    async def start(self, script: Script, request_id: str = "r-1") -> str:
        """Start `script` as long work, and give the work's id."""
        self.scripts.append(script)
        found = await self.act(STARTS, check="c-1", request_id=request_id)
        assert isinstance(found, dict), found
        operation = cast(dict[str, Any], found["operation"])
        return operation["id"]

    async def row(self, operation_id: str) -> OperationRow:
        found = await self.store.get(operation_id)
        assert isinstance(found, OperationRow), found
        return found

    async def ended(self, operation_id: str) -> OperationRow:
        """Wait until the work's task has ended, and give its row."""
        for _ in range(200):
            if operation_id not in self.work.running():
                return await self.row(operation_id)
            await asyncio.sleep(0)
        raise AssertionError(f"{operation_id} never ended")


def _bench(
    folder: Path,
    store_of: Callable[[OperationStore], OperationStore],
    acts_of: Callable[[ActStore], ActStore] = lambda acts: acts,
) -> Bench:
    connection = opened(folder / "state.db")
    clock = FakeClock()
    log = SqliteEventLog(connection, {}, LIMIT)
    hub = TellingHub()
    store = store_of(SqliteOperationStore(connection, LIMIT))
    context = LinkContext(
        log=log,
        status=_no_status,
        inbox=InMemoryInbox(LIMIT),
        feed=quiet_feed(log),
        signals=hub,
        ahead=lambda: {},
        **vars(outbox_parts(log, clock)),
        settings=settings_parts(),
        operations=LongWork(store, clock, hub),
    )
    parts = RunnerParts(
        acts=acts_of(SqliteActStore(connection, clock, LIMIT)),
        challenges=Challenges(clock, CountingIds("ch")),
        clock=clock,
        safe=False,
        reading=lambda: False,
        saved=lambda: None,
        lock=asyncio.Lock(),
        ids=CountingIds("op"),
    )
    scripts: list[Script] = []

    async def handle(context: LinkContext, params: Any, client: str) -> Plan:
        script = scripts[-1]
        return Plan(Started(script), state="")

    rows = {STARTS: ActRow(handler=handle), **ACTS}
    runner = ActRunner(context, parts, rows, LEVELS)
    return Bench(connection, clock, hub, context, runner, store, scripts)


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return _bench(tmp_path, lambda store: store)


async def _no_status() -> records.Status | Failure:
    raise AssertionError("no act reads the status")


def scene(test: Callable[[], Awaitable[None]]) -> None:
    asyncio.run(asyncio.wait_for(test(), WAIT_S))


def _done_with(result: JsonValue) -> Script:
    async def work(progress: Progress) -> JsonValue:
        return result

    return work


def _held_until(gate: asyncio.Event, result: JsonValue = None) -> Script:
    async def work(progress: Progress) -> JsonValue:
        await gate.wait()
        return result

    return work


# The start.


def test_the_act_answers_at_once_with_the_work_running(bench: Bench) -> None:
    async def test() -> None:
        gate = asyncio.Event()
        bench.scripts.append(_held_until(gate))
        found = await bench.act(STARTS, check="c-1", request_id="r-1")
        assert isinstance(found, dict), found
        assert found["operation"] == {
            "id": "op-0001",
            "started_by": STARTS,
            "state": "running",
            "started_at": "2026-11-26T07:35:12.345Z",
            "ended_at": None,
            "done": None,
            "of": None,
            "line": None,
            "failure": None,
            "result": None,
        }
        assert isinstance(found["at_pos"], int)
        row = await bench.row("op-0001")
        # What it was asked, without the act's own request id.
        assert (row.state, row.params) == ("running", {"check": "c-1"})
        assert bench.work.running() == ("op-0001",)
        gate.set()
        await bench.ended("op-0001")

    scene(test)


def test_a_repeat_of_the_start_gives_the_first_answer_and_starts_nothing(
    bench: Bench,
) -> None:
    async def test() -> None:
        gate = asyncio.Event()
        bench.scripts.append(_held_until(gate))
        first = await bench.act(STARTS, check="c-1", request_id="r-1")
        assert isinstance(first, dict), first
        again = await bench.act(STARTS, check="c-1", request_id="r-1")
        assert again == first
        assert bench.work.running() == ("op-0001",)
        rows = await bench.store.all()
        assert not isinstance(rows, Failure)
        assert [row.operation_id for row in rows] == ["op-0001"]
        gate.set()
        await bench.ended("op-0001")

    scene(test)


def test_a_start_whose_save_fails_starts_no_work(tmp_path: Path) -> None:
    bench = _bench(tmp_path, lambda store: store, FailingSave)
    ran: list[str] = []

    async def work(progress: Progress) -> JsonValue:
        ran.append("ran")
        return None

    async def test() -> None:
        bench.scripts.append(work)
        found = await bench.act(STARTS, check="c-1", request_id="r-1")
        assert found == MADE_UP_FAILURE
        for _ in range(5):
            await asyncio.sleep(0)
        assert (bench.work.running(), ran, bench.hub.moved) == ((), [], [])

    scene(test)


# The end.


def test_work_that_gives_its_result_ends_done_with_it(bench: Bench) -> None:
    async def test() -> None:
        operation_id = await bench.start(_done_with({"passed": 3}))
        row = await bench.ended(operation_id)
        assert (row.state, row.result, row.failure) == ("done", {"passed": 3}, None)
        assert row.ended_at == "2026-11-26T07:35:12.345Z"
        # Told at its start and at its end, and the list's mark moved.
        assert bench.hub.moved == [operation_id, operation_id]
        assert bench.hub.collections == ["operations"]

    scene(test)


def test_work_that_refuses_ends_failed_with_its_reason(bench: Bench) -> None:
    async def test() -> None:
        async def work(progress: Progress) -> Refusal:
            return refusal("local_model_down", "The model on this Mac is not up.")

        operation_id = await bench.start(work)
        await bench.ended(operation_id)
        found = await operation_get(
            bench.context, records.OperationGetParams(operation=operation_id)
        )
        assert isinstance(found, records.OperationGetReturns), found
        failure = found.operation.failure
        assert found.operation.state == "failed"
        assert failure is not None
        assert (failure.kind, failure.reason, failure.detail) == (
            "unavailable",
            "local_model_down",
            None,
        )
        assert failure.message.text == "The model on this Mac is not up."

    scene(test)


# The cancel.


def test_a_cancel_raises_the_flag_and_the_work_ends_cancelled(bench: Bench) -> None:
    async def test() -> None:
        seen: list[bool] = []
        gate = asyncio.Event()

        async def work(progress: Progress) -> JsonValue:
            seen.append(progress.cancel_asked)
            await gate.wait()
            seen.append(progress.cancel_asked)
            return {"passed": 1}

        operation_id = await bench.start(work)
        await asyncio.sleep(0)
        answer = await bench.act(
            "operation.cancel", operation=operation_id, request_id="r-2"
        )
        assert isinstance(answer, dict), answer
        assert (await bench.row(operation_id)).cancel_asked is True
        gate.set()
        row = await bench.ended(operation_id)
        assert seen == [False, True]
        # What it gave is dropped: you asked it to stop.
        assert (row.state, row.result) == ("cancelled", None)

    scene(test)


def test_a_cancel_of_work_that_ended_changes_nothing(bench: Bench) -> None:
    async def test() -> None:
        operation_id = await bench.start(_done_with({"passed": 3}))
        before = await bench.ended(operation_id)
        answer = await bench.act(
            "operation.cancel", operation=operation_id, request_id="r-2"
        )
        assert isinstance(answer, dict), answer
        assert await bench.row(operation_id) == before

    scene(test)


def test_a_cancel_of_work_never_started_is_refused(bench: Bench) -> None:
    async def test() -> None:
        found = await bench.act("operation.cancel", operation="op-9", request_id="r-2")
        assert isinstance(found, Refusal), found
        assert found.reason == "no_such"

    scene(test)


# The progress.


def test_progress_is_saved_and_told_at_most_twice_a_second(bench: Bench) -> None:
    async def test() -> None:
        gate = asyncio.Event()

        async def work(progress: Progress) -> JsonValue:
            await progress.step(1, 4, "Checking fact 1.")
            bench.clock.seconds += 0.1
            await progress.step(2, 4, "Checking fact 2.")
            await progress.step(3, 4, "Checking fact 3.")
            await gate.wait()
            return None

        operation_id = await bench.start(work)
        for _ in range(20):
            await asyncio.sleep(0)
        row = await bench.row(operation_id)
        assert (row.done, row.of, row.line) == (3, 4, "Checking fact 3.")
        # Told at its start and at its first step. The next two steps came
        # within the half second, so one signal waited out the rest of it.
        assert bench.hub.moved == [operation_id] * 3
        assert bench.clock.slept == [pytest.approx(PROGRESS_EVERY_S - 0.1)]
        gate.set()
        await bench.ended(operation_id)

    scene(test)


def test_a_failed_save_of_progress_is_a_fault(tmp_path: Path) -> None:
    bench = _bench(tmp_path, FailingProgress)

    async def test() -> None:
        async def work(progress: Progress) -> JsonValue:
            await progress.step(1, 2, "Halfway.")
            return None

        watching = asyncio.ensure_future(bench.work.until_failed())
        await bench.start(work)
        assert await watching == MADE_UP_FAILURE

    scene(test)


# The faults.


def test_a_store_failure_the_work_gives_is_a_fault(bench: Bench) -> None:
    async def test() -> None:
        async def work(progress: Progress) -> Failure:
            return MADE_UP_FAILURE

        watching = asyncio.ensure_future(bench.work.until_failed())
        operation_id = await bench.start(work)
        assert await watching == MADE_UP_FAILURE
        # Its row stays running: the next start fails it.
        assert (await bench.row(operation_id)).state == "running"

    scene(test)


def test_an_exception_in_the_work_is_raised_where_the_service_waits(
    bench: Bench,
) -> None:
    async def test() -> None:
        async def work(progress: Progress) -> JsonValue:
            raise RuntimeError("a made-up bug")

        watching = asyncio.ensure_future(bench.work.until_failed())
        await bench.start(work)
        with pytest.raises(RuntimeError, match="a made-up bug"):
            await watching

    scene(test)


def test_the_service_ending_cancels_the_work_and_leaves_its_row_running(
    bench: Bench,
) -> None:
    async def test() -> None:
        watching = asyncio.ensure_future(bench.work.until_failed())
        operation_id = await bench.start(_held_until(asyncio.Event()))
        await asyncio.sleep(0)
        watching.cancel()
        await asyncio.gather(watching, return_exceptions=True)
        for _ in range(5):
            await asyncio.sleep(0)
        assert bench.work.running() == ()
        assert (await bench.row(operation_id)).state == "running"

    scene(test)


def test_a_run_after_a_fault_fails_the_rows_left_running_then_waits(
    bench: Bench,
) -> None:
    async def test() -> None:
        async def failing(progress: Progress) -> Failure:
            return MADE_UP_FAILURE

        watching = asyncio.ensure_future(bench.work.until_failed())
        held = await bench.start(_held_until(asyncio.Event()), request_id="r-1")
        failed = await bench.start(failing, request_id="r-2")
        assert await watching == MADE_UP_FAILURE
        await bench.ended(held)
        bench.hub.moved.clear()
        # Safe mode runs the link again in the same process.
        again = asyncio.ensure_future(bench.work.until_failed())
        for _ in range(20):
            await asyncio.sleep(0)
        assert not again.done()
        for operation_id in (held, failed):
            row = await bench.row(operation_id)
            assert (row.state, row.failure) == ("failed", CUT_OFF)
        assert sorted(bench.hub.moved) == [held, failed]
        # The next fault is a fault of its own.
        bench.work.fault(MADE_UP_FAILURE)
        assert await again == MADE_UP_FAILURE

    scene(test)


def test_work_whose_end_could_not_be_saved_is_failed_at_the_run_after(
    tmp_path: Path,
) -> None:
    bench = _bench(tmp_path, FailingFirstEnd)

    async def test() -> None:
        watching = asyncio.ensure_future(bench.work.until_failed())
        operation_id = await bench.start(_done_with("made-up result"))
        assert await watching == MADE_UP_FAILURE
        again = asyncio.ensure_future(bench.work.until_failed())
        for _ in range(20):
            await asyncio.sleep(0)
        row = await bench.row(operation_id)
        assert (row.state, row.failure) == ("failed", CUT_OFF)
        again.cancel()
        await asyncio.gather(again, return_exceptions=True)

    scene(test)


def test_a_row_ended_before_the_run_after_is_left_as_it_is(bench: Bench) -> None:
    async def test() -> None:
        watching = asyncio.ensure_future(bench.work.until_failed())
        operation_id = await bench.start(_held_until(asyncio.Event()))
        bench.work.fault(MADE_UP_FAILURE)
        assert await watching == MADE_UP_FAILURE
        await bench.ended(operation_id)
        # As a task cancelled in its own end's save may leave it.
        done = OperationEnd(state="done", at="2026-12-01T09:00:00.000Z")
        assert await bench.store.end(operation_id, done) is None
        again = asyncio.ensure_future(bench.work.until_failed())
        for _ in range(20):
            await asyncio.sleep(0)
        assert not again.done()
        assert (await bench.row(operation_id)).state == "done"
        again.cancel()
        await asyncio.gather(again, return_exceptions=True)

    scene(test)


# The reads.


def test_the_list_holds_running_and_lately_ended_work_newest_first(
    bench: Bench,
) -> None:
    async def test() -> None:
        old = await bench.start(_done_with(None), request_id="r-1")
        await bench.ended(old)
        bench.clock.wall += timedelta(hours=1)
        ended = await bench.start(_done_with(None), request_id="r-2")
        await bench.ended(ended)
        gate = asyncio.Event()
        running = await bench.start(_held_until(gate), request_id="r-3")
        bench.clock.wall += timedelta(hours=23, minutes=30)
        listed = await operation_list(bench.context, records.OperationListParams())
        assert isinstance(listed, records.OperationListReturns), listed
        assert [op.id for op in listed.operations] == [running, ended]
        gate.set()
        await bench.ended(running)

    scene(test)


def test_the_list_s_mark_moves_on_an_end_and_not_on_progress(bench: Bench) -> None:
    async def test() -> None:
        go_on = asyncio.Event()
        stepped = asyncio.Event()
        finish = asyncio.Event()

        async def work(progress: Progress) -> JsonValue:
            await go_on.wait()
            await progress.step(1, 2, "Halfway.")
            stepped.set()
            await finish.wait()
            return None

        params = records.OperationListParams()
        operation_id = await bench.start(work)
        first = await operation_list(bench.context, params)
        go_on.set()
        await stepped.wait()
        second = await operation_list(bench.context, params)
        finish.set()
        await bench.ended(operation_id)
        third = await operation_list(bench.context, params)
        assert isinstance(first, records.OperationListReturns)
        assert isinstance(second, records.OperationListReturns)
        assert isinstance(third, records.OperationListReturns)
        assert first.rev == second.rev != third.rev

    scene(test)


def test_work_never_started_is_not_found(bench: Bench) -> None:
    async def test() -> None:
        found = await operation_get(
            bench.context, records.OperationGetParams(operation="op-9")
        )
        assert isinstance(found, Refusal), found
        assert found.reason == "no_such"

    scene(test)

"""The service removes saved files, such as images, once no chat uses them."""

import asyncio
import dataclasses
import logging
from collections.abc import Set
from datetime import timedelta
from pathlib import Path

import pytest

from lamplighter.adapters import FileBlobStore
from lamplighter.adapters.sqlite import SqliteEffectLedger, SqliteEventLog
from lamplighter.app.config import load_config
from lamplighter.app.file_sweep import FileSweep
from lamplighter.app.main import file_sweep
from lamplighter.app.service import run_service
from lamplighter.app.ticker import TICK_S
from lamplighter.ports import BlobHandle, Failure, NewEvent, to_plain
from tests.fake_clock import FakeClock
from tests.service_kit import Served, ended, served, stop_politely
from tests.sqlite.helpers import AT, opened
from tests.store_samples import action
from tests.test_safe_mode import safe_start
from tests.test_store_commands import settings_for

LIMIT = 10_000
NOTHING: frozenset[str] = frozenset()


class Sweeps:
    """The removal, faked: it notes the deleted chats' files it was given."""

    def __init__(self) -> None:
        self.given: list[Set[str]] = []
        self.answer: bool | Failure = True

    async def sweep(self, deleted: Set[str]) -> bool | Failure:
        self.given.append(deleted)
        return self.answer


def tick(sweeping: FileSweep) -> None:
    asyncio.run(sweeping(0.0))


def test_the_first_tick_of_each_utc_day_sweeps() -> None:
    sweeps, clock = Sweeps(), FakeClock()
    sweeping = FileSweep(sweeps.sweep, clock)
    tick(sweeping)
    tick(sweeping)
    assert sweeps.given == [NOTHING]
    clock.wall += timedelta(days=1)
    tick(sweeping)
    assert sweeps.given == [NOTHING, NOTHING]


def test_the_tick_after_a_chat_is_deleted_sweeps_its_files_once() -> None:
    sweeps = Sweeps()
    sweeping = FileSweep(sweeps.sweep, FakeClock())
    tick(sweeping)
    sweeping.chat_deleted({"a", "b"})
    sweeping.chat_deleted({"c"})
    tick(sweeping)
    tick(sweeping)
    assert sweeps.given == [NOTHING, {"a", "b", "c"}]


def test_a_sweep_held_up_by_a_command_is_tried_at_the_next_tick() -> None:
    sweeps = Sweeps()
    sweeping = FileSweep(sweeps.sweep, FakeClock())
    sweeping.chat_deleted({"a"})
    sweeps.answer = False
    tick(sweeping)
    sweeps.answer = True
    tick(sweeping)
    tick(sweeping)
    assert sweeps.given == [{"a"}, {"a"}]


def test_a_sweep_that_fails_is_said_and_tried_again_the_next_day(
    caplog: pytest.LogCaptureFixture,
) -> None:
    sweeps, clock = Sweeps(), FakeClock()
    sweeping = FileSweep(sweeps.sweep, clock)
    sweeps.answer = Failure("unavailable", "none", "No made-up store.", "test")
    with caplog.at_level(logging.WARNING):
        tick(sweeping)
        tick(sweeping)
    assert [r.getMessage() for r in caplog.records] == [
        "Unused files could not be removed: No made-up store."
    ]
    clock.wall += timedelta(days=1)
    tick(sweeping)
    assert len(sweeps.given) == 2


def test_a_chat_deleted_while_a_sweep_runs_is_swept_next() -> None:
    given: list[Set[str]] = []

    async def deleting(deleted: Set[str]) -> bool | Failure:
        given.append(deleted)
        if len(given) == 1:
            sweeping.chat_deleted({"late"})
        return True

    sweeping = FileSweep(deleting, FakeClock())
    tick(sweeping)
    tick(sweeping)
    assert given == [NOTHING, {"late"}]


class Store:
    """A store in a folder of its own, and the service's sweep of it."""

    def __init__(self, tmp_path: Path) -> None:
        self.clock = FakeClock()
        folder = tmp_path / "store"
        self.connection = opened(folder / "state.db")
        self.log = SqliteEventLog(self.connection, {}, LIMIT)
        self.blobs = FileBlobStore(folder / "blobs", self.clock, LIMIT)
        config = load_config(settings_for(tmp_path))
        self.sweeping = file_sweep(config, self.clock)

    def put(self, data: bytes) -> BlobHandle:
        handle = asyncio.run(self.blobs.put(data, "image/png"))
        assert isinstance(handle, BlobHandle)
        return handle

    def used(self, session_id: str, handle: BlobHandle) -> None:
        event = NewEvent(type="note", v=1, payload={"file": to_plain(handle)}, at=AT)
        appended = asyncio.run(self.log.append(session_id, [event], 0))
        assert not isinstance(appended, Failure)

    def held(self, *handles: BlobHandle) -> list[bool]:
        return [asyncio.run(self.blobs.exists(each)) is True for each in handles]


def test_an_image_left_in_no_message_goes_after_a_day(tmp_path: Path) -> None:
    store = Store(tmp_path)
    left, sent = store.put(b"left"), store.put(b"sent")
    store.used("sess-a", sent)
    # It may still stand in a message not sent yet.
    store.clock.wall += timedelta(hours=23)
    tick(store.sweeping)
    assert store.held(left, sent) == [True, True]
    store.clock.wall += timedelta(days=1)
    tick(store.sweeping)
    assert store.held(left, sent) == [False, True]


def test_a_deleted_chat_s_image_goes_at_once_unless_another_chat_uses_it(
    tmp_path: Path,
) -> None:
    store = Store(tmp_path)
    alone, shared, waiting = (store.put(each) for each in (b"one", b"two", b"three"))
    store.used("sess-kept", shared)
    store.clock.wall += timedelta(hours=2)
    tick(store.sweeping)
    store.sweeping.chat_deleted({alone.sha256, shared.sha256})
    tick(store.sweeping)
    assert store.held(alone, shared, waiting) == [False, True, True]


def test_nothing_goes_while_a_command_is_at_work(tmp_path: Path) -> None:
    store = Store(tmp_path)
    left = store.put(b"left")
    ledger = SqliteEffectLedger(store.connection, store.clock, LIMIT)
    begun = asyncio.run(ledger.begin(action("sess-a"), None, None))
    assert not isinstance(begun, Failure)
    store.clock.wall += timedelta(days=2)
    tick(store.sweeping)
    assert store.held(left) == [True]


def test_the_running_service_sweeps_out_of_safe_mode_only(short_tmp: Path) -> None:
    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        for _ in range(3):
            await made.clock.advance(TICK_S)
        stop_politely()
        return await ended(running)

    for start, wanted in ((served, 1), (safe_start, 0)):
        sweeps = Sweeps()
        made = start(short_tmp / f"store-{wanted}")
        parts = dataclasses.replace(
            made.parts, file_sweep=FileSweep(sweeps.sweep, made.clock)
        )
        assert asyncio.run(scene(dataclasses.replace(made, parts=parts))) == 0
        assert len(sweeps.given) == wanted

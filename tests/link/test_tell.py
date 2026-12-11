"""Telling a notice: the event and its rows saved together, each episode once."""

import asyncio
import sqlite3
from collections.abc import Coroutine
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters.counting_ids import CountingIds
from lamplighter.adapters.sqlite import SqliteActStore, SqliteEventLog, SqliteOutbox
from lamplighter.app.link import Teller, TellParts, Told
from lamplighter.ports import (
    ActChange,
    ActStore,
    Event,
    Failure,
    Outbound,
    SavedAct,
    notice_out_id,
    phone_copy_out_id,
    service_session_id,
)
from tests.fake_clock import FakeClock
from tests.sqlite.helpers import opened

LIMIT = 200_000
DOWN = Told(
    kind="program_down",
    text="The local model is not answering.",
    needs_you=True,
    about={"program": "local model"},
    episode="2026-11-26T07:35:12.345Z began",
)
MADE_UP_FAILURE = Failure(
    kind="unavailable", effect="none", message="made up", source="test"
)


class FailingActs:
    """An act store whose every save fails. Satisfies ActStore."""

    async def save(self, act: SavedAct | None, change: ActChange) -> int | Failure:
        return MADE_UP_FAILURE

    async def note(self, act: SavedAct) -> int | Failure:
        return MADE_UP_FAILURE

    async def find(self, request_id: str) -> SavedAct | None | Failure:
        return None

    async def drop_before(self, at: str) -> int | Failure:
        return 0


@dataclass
class Bench:
    """A teller on the SQLite stores, and what it called."""

    connection: sqlite3.Connection
    log: SqliteEventLog
    outbox: SqliteOutbox
    lock: asyncio.Lock
    copies: list[bool] = field(default_factory=lambda: [True])
    saves: list[None] = field(default_factory=lambda: [])
    teller: Teller | None = None

    def tell(self, told: Told) -> Failure | None:
        assert self.teller is not None
        return run(self.teller.tell(told))

    def notices(self) -> list[Event]:
        events = run(self.log.read(service_session_id(), 0))
        assert not isinstance(events, Failure), events
        return [event for event in events if event.type == "notice_saved"]

    def rows(self) -> tuple[Outbound, ...]:
        due = run(self.outbox.due())
        assert not isinstance(due, Failure), due
        return due


def run[T](call: Coroutine[Any, Any, T]) -> T:
    return asyncio.run(call)


def made_bench(path: Path, acts: ActStore | None = None) -> Bench:
    connection = opened(path)
    clock = FakeClock()
    log = SqliteEventLog(connection, {}, LIMIT)
    outbox = SqliteOutbox(connection, clock, LIMIT)
    bench = Bench(connection, log, outbox, asyncio.Lock())
    bench.teller = Teller(
        TellParts(
            acts=acts or SqliteActStore(connection, clock, LIMIT),
            log=log,
            clock=clock,
            ids=CountingIds("n"),
            lock=bench.lock,
            copies=lambda: bench.copies[0],
            saved=lambda: bench.saves.append(None),
        )
    )
    return bench


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return made_bench(tmp_path / "state.db")


def test_a_notice_that_needs_you_is_saved_with_a_row_for_each_place(
    bench: Bench,
) -> None:
    assert bench.tell(DOWN) is None
    events = run(bench.log.read(service_session_id(), 0))
    assert not isinstance(events, Failure)
    assert [event.type for event in events] == ["session_started", "notice_saved"]
    (saved,) = bench.notices()
    notice_id = saved.payload["notice"]
    assert isinstance(notice_id, str)
    mac = notice_out_id(notice_id)
    assert saved.payload == {
        "notice": notice_id,
        "notice_kind": "program_down",
        "text": "The local model is not answering.",
        "needs_you": True,
        "out_id": mac,
        "to_phone": True,
        "episode": "2026-11-26T07:35:12.345Z began",
        "about": {"program": "local model"},
    }
    rows = {(out.out_id, out.place, out.kind, out.text) for out in bench.rows()}
    assert rows == {
        (mac, "mac", "notice", DOWN.text),
        (phone_copy_out_id(mac), "phone", "notice", DOWN.text),
    }
    assert all(out.session_id == service_session_id() for out in bench.rows())
    assert bench.saves == [None]


@pytest.mark.parametrize("why", ["needs you not", "no copies"])
def test_a_notice_goes_to_the_mac_alone(bench: Bench, why: str) -> None:
    told = Told(kind="was_off", text="The service was off.", needs_you=False)
    if why == "no copies":
        bench.copies[0] = False
        told = DOWN
    assert bench.tell(told) is None
    (saved,) = bench.notices()
    assert saved.payload["to_phone"] is False
    assert [out.place for out in bench.rows()] == ["mac"]


def test_a_state_told_again_in_the_same_episode_is_saved_once(bench: Bench) -> None:
    assert bench.tell(DOWN) is None
    assert bench.tell(DOWN) is None
    assert len(bench.notices()) == 1
    assert len(bench.rows()) == 2
    assert bench.saves == [None]


def test_a_new_episode_kind_or_subject_is_told_again(bench: Bench) -> None:
    answering = Told(
        kind="program_down",
        text="The local model is answering again.",
        needs_you=False,
        about={"program": "local model"},
        episode="2026-11-26T07:35:12.345Z ended",
    )
    other_program = Told(
        kind="program_down",
        text="The heartbeat is not answering.",
        needs_you=True,
        about={"program": "heartbeat"},
        episode=DOWN.episode,
    )
    other_kind = Told(
        kind="jobs_file",
        text="The jobs file does not load.",
        needs_you=True,
        about={"program": "local model"},
        episode=DOWN.episode,
    )
    for told in (DOWN, answering, other_program, other_kind):
        assert bench.tell(told) is None
    # The newest of a kind and subject decides: the program is down again.
    assert bench.tell(DOWN) is None
    assert bench.tell(DOWN) is None
    texts = [event.payload["text"] for event in bench.notices()]
    assert texts == [
        DOWN.text,
        answering.text,
        other_program.text,
        other_kind.text,
        DOWN.text,
    ]


def test_a_notice_with_no_episode_is_always_saved(bench: Bench) -> None:
    key = Told(kind="key_enrolled", text="A key was enrolled.", needs_you=True)
    assert bench.tell(key) is None
    assert bench.tell(key) is None
    assert len(bench.notices()) == 2


def test_a_failed_save_is_given_and_nothing_is_shown(tmp_path: Path) -> None:
    bench = made_bench(tmp_path / "state.db", FailingActs())
    assert bench.tell(DOWN) == MADE_UP_FAILURE
    assert bench.saves == []
    assert bench.rows() == ()


def test_a_notice_waits_for_the_act_lock(bench: Bench) -> None:
    async def scene() -> tuple[int, int]:
        assert bench.teller is not None
        await bench.lock.acquire()
        telling = asyncio.ensure_future(bench.teller.tell(DOWN))
        for _ in range(5):
            await asyncio.sleep(0)
        during = len(await _notices(bench))
        bench.lock.release()
        assert await asyncio.wait_for(telling, 5.0) is None
        return during, len(await _notices(bench))

    assert asyncio.run(scene()) == (0, 1)


async def _notices(bench: Bench) -> list[Event]:
    events = await bench.log.read(service_session_id(), 0)
    assert not isinstance(events, Failure), events
    return [event for event in events if event.type == "notice_saved"]

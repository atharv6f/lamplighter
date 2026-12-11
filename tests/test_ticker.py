"""The service's ticker on a waiting clock: the heartbeat, a gap, jobs, the starts."""

import asyncio
import dataclasses
import logging
from pathlib import Path

import pytest

from lamplighter.app.heartbeat_file import last_alive
from lamplighter.app.safe_mode import STARTS_FILE, count_start
from lamplighter.app.ticker import (
    SETTLED_S,
    TICK_S,
    WAKE_SETTLE_S,
    TickerParts,
    run_ticker,
)
from lamplighter.ports import Failure, utc_text
from tests.waiting_clock import WaitingClock, settle


class Ticking:
    def __init__(self, folder: Path, safe_mode: bool = False) -> None:
        self.clock = WaitingClock()
        self.folder = folder
        self.woken = 0
        self.parts = TickerParts(
            folder=folder,
            clock=self.clock,
            up_at=self.clock.monotonic(),
            safe_mode=safe_mode,
            woken=self._woken,
        )

    def _woken(self) -> None:
        self.woken += 1

    def alive(self) -> str:
        found = last_alive(self.folder)
        assert found is not None
        return utc_text(found)


def test_each_tick_writes_the_wall_time_even_after_it_steps_back(
    tmp_path: Path,
) -> None:
    async def scene(made: Ticking) -> None:
        task = asyncio.ensure_future(run_ticker(made.parts))
        await settle()
        assert made.alive() == utc_text(made.clock.now())
        # A wall clock set back an hour does not hold the next tick back.
        await made.clock.step_wall(-3_600)
        await made.clock.advance(TICK_S)
        assert made.alive() == utc_text(made.clock.now())
        assert made.woken == 0
        task.cancel()

    asyncio.run(scene(Ticking(tmp_path)))


def test_a_gap_on_the_monotonic_clock_is_logged_as_a_wake(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    async def scene(made: Ticking) -> None:
        task = asyncio.ensure_future(run_ticker(made.parts))
        await settle()
        await made.clock.advance(TICK_S)
        assert made.woken == 0
        # The Mac slept for a minute past the next tick.
        made.clock.seconds += 60
        await made.clock.advance(0)
        assert made.woken == 1
        task.cancel()

    with caplog.at_level(logging.INFO):
        asyncio.run(scene(Ticking(tmp_path)))
    assert "A gap of 60 s since the last tick: treated as a wake." in caplog.messages


def test_ten_minutes_up_empties_the_starts_and_safe_mode_keeps_them(
    tmp_path: Path,
) -> None:
    async def scene(made: Ticking) -> None:
        assert count_start(made.folder, made.clock.now(), 9) is False
        task = asyncio.ensure_future(run_ticker(made.parts))
        await made.clock.advance(SETTLED_S - 1)
        assert (made.folder / STARTS_FILE).read_text() != ""
        await made.clock.advance(TICK_S)
        task.cancel()

    normal = tmp_path / "normal"
    normal.mkdir()
    asyncio.run(scene(Ticking(normal)))
    assert (normal / STARTS_FILE).read_text() == ""
    safe = tmp_path / "safe"
    safe.mkdir()
    asyncio.run(scene(Ticking(safe, safe_mode=True)))
    assert (safe / STARTS_FILE).read_text() != ""


def test_a_heartbeat_that_cannot_be_written_ends_the_ticker(tmp_path: Path) -> None:
    async def scene(made: Ticking) -> Failure:
        return await asyncio.wait_for(run_ticker(made.parts), timeout=5)

    ended = asyncio.run(scene(Ticking(tmp_path / "missing")))
    assert ended.kind == "unavailable"


def test_a_store_failure_in_the_jobs_part_ends_the_ticker_with_it(
    tmp_path: Path,
) -> None:
    broken = Failure(kind="unavailable", effect="none", message="Made-up.", source="t")
    asked: list[float] = []

    async def jobs() -> Failure:
        asked.append(made.clock.monotonic())
        return broken

    made = Ticking(tmp_path)
    made.parts = dataclasses.replace(made.parts, jobs=jobs)

    async def scene() -> Failure:
        return await asyncio.wait_for(run_ticker(made.parts), timeout=5)

    assert asyncio.run(scene()) == broken
    assert len(asked) == 1


def test_a_store_failure_in_a_watcher_ends_the_ticker_before_jobs(
    tmp_path: Path,
) -> None:
    broken = Failure(kind="unavailable", effect="none", message="Made-up.", source="t")
    jobs_asked: list[float] = []

    async def watcher(at: float) -> Failure:
        del at
        return broken

    async def jobs() -> None:
        jobs_asked.append(made.clock.monotonic())

    made = Ticking(tmp_path)
    made.parts = dataclasses.replace(made.parts, watchers=(watcher,), jobs=jobs)

    async def scene() -> Failure:
        return await asyncio.wait_for(run_ticker(made.parts), timeout=5)

    assert asyncio.run(scene()) == broken
    assert jobs_asked == []


def test_jobs_wait_a_minute_awake_after_each_wake(tmp_path: Path) -> None:
    asked: list[float] = []

    async def jobs() -> None:
        asked.append(made.clock.monotonic())

    made = Ticking(tmp_path)
    made.parts = dataclasses.replace(made.parts, jobs=jobs)

    async def scene() -> None:
        task = asyncio.ensure_future(run_ticker(made.parts))
        await settle()
        assert asked == [0.0]
        # A dark wake after ten minutes asleep: the network may be down.
        made.clock.seconds += 600
        await made.clock.advance(0)
        await made.clock.advance(TICK_S)
        assert asked == [0.0]
        # Asleep again before the minute is up, then a full wake.
        made.clock.seconds += 600
        await made.clock.advance(0)
        woke = made.clock.monotonic()
        await made.clock.advance(WAKE_SETTLE_S - TICK_S)
        assert asked == [0.0]
        await made.clock.advance(TICK_S)
        assert asked[1:] == [woke + WAKE_SETTLE_S]
        task.cancel()

    asyncio.run(scene())

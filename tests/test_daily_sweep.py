"""The service sweeps the screen's datasets once a UTC day, under the screen's lock."""

import asyncio
import dataclasses
import logging
import os
from datetime import timedelta
from pathlib import Path

import pytest

from lamplighter.app.daily_sweep import DailySweep
from lamplighter.app.service import run_service
from lamplighter.app.single_instance import lock_store
from lamplighter.app.ticker import TICK_S
from lamplighter.ports import Failure
from tests.fake_clock import FakeClock
from tests.service_kit import Served, ended, served, stop_politely
from tests.test_safe_mode import safe_start


class Sweeps:
    """The sweep, faked: it notes each run and whether the lock was held."""

    def __init__(self, home: Path) -> None:
        self.home = home
        self.runs = 0
        self.locked: list[bool] = []
        self.failure: Failure | None = None
        self.raises: BaseException | None = None

    async def sweep(self) -> Failure | None:
        self.runs += 1
        other = lock_store(self.home)
        self.locked.append(other is None)
        if other is not None:
            os.close(other)
        if self.raises is not None:
            raise self.raises
        return self.failure


def daily(tmp_path: Path) -> tuple[DailySweep, Sweeps, FakeClock]:
    home = tmp_path / "screen"
    home.mkdir()
    sweeps, clock = Sweeps(home), FakeClock()
    return DailySweep(home, sweeps.sweep, clock), sweeps, clock


def tick(sweeping: DailySweep) -> None:
    asyncio.run(sweeping(0.0))


def test_the_first_tick_of_each_utc_day_sweeps_under_the_lock(tmp_path: Path) -> None:
    sweeping, sweeps, clock = daily(tmp_path)
    tick(sweeping)
    tick(sweeping)
    assert (sweeps.runs, sweeps.locked) == (1, [True])
    # START is 07:35 UTC: the rest of that day sweeps nothing more.
    clock.wall += timedelta(hours=16)
    tick(sweeping)
    assert sweeps.runs == 1
    clock.wall += timedelta(hours=1)
    tick(sweeping)
    assert sweeps.runs == 2
    # The lock is let go after each sweep.
    held = lock_store(sweeps.home)
    assert held is not None
    os.close(held)


def test_a_day_s_sweep_waits_while_a_screen_command_holds_the_lock(
    tmp_path: Path,
) -> None:
    sweeping, sweeps, _ = daily(tmp_path)
    held = lock_store(sweeps.home)
    assert held is not None
    tick(sweeping)
    assert sweeps.runs == 0
    os.close(held)
    tick(sweeping)
    assert sweeps.runs == 1


def test_with_no_screen_folder_nothing_is_swept_or_made(tmp_path: Path) -> None:
    sweeps, clock = Sweeps(tmp_path / "screen"), FakeClock()
    tick(DailySweep(tmp_path / "screen", sweeps.sweep, clock))
    assert sweeps.runs == 0
    assert not (tmp_path / "screen").exists()


def test_a_sweep_that_fails_is_said_and_tried_again_the_next_day(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    sweeping, sweeps, clock = daily(tmp_path)
    sweeps.failure = Failure("unavailable", "none", "No made-up store.", "test")
    with caplog.at_level(logging.WARNING):
        tick(sweeping)
        tick(sweeping)
    assert sweeps.runs == 1
    assert [r.getMessage() for r in caplog.records] == [
        "The screen's daily sweep failed: No made-up store."
    ]
    clock.wall += timedelta(days=1)
    tick(sweeping)
    assert sweeps.runs == 2


def test_the_running_service_sweeps_at_its_first_tick_out_of_safe_mode(
    short_tmp: Path,
) -> None:
    async def scene(made: Served) -> int:
        running = asyncio.ensure_future(run_service(made.config, made.parts))
        for _ in range(3):
            await made.clock.advance(TICK_S)
        stop_politely()
        return await ended(running)

    for start, sweeps_wanted in ((served, 1), (safe_start, 0)):
        home = short_tmp / f"screen-{sweeps_wanted}"
        home.mkdir()
        sweeps = Sweeps(home)
        made = start(short_tmp / f"store-{sweeps_wanted}")
        sweeping = DailySweep(home, sweeps.sweep, made.clock)
        made = dataclasses.replace(
            made, parts=dataclasses.replace(made.parts, screen_sweep=sweeping)
        )
        assert asyncio.run(scene(made)) == 0
        assert sweeps.runs == sweeps_wanted


@pytest.mark.parametrize(
    "error", [ValueError("A made-up broken setting."), OSError("A made-up stuck file.")]
)
def test_a_sweep_that_raises_is_logged_and_tried_again_the_next_day(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, error: Exception
) -> None:
    sweeping, sweeps, clock = daily(tmp_path)
    sweeps.raises = error
    with caplog.at_level(logging.WARNING):
        tick(sweeping)
        tick(sweeping)
    assert sweeps.runs == 1
    assert f"The screen's daily sweep failed: {error}" in caplog.text
    clock.wall += timedelta(days=1)
    tick(sweeping)
    assert sweeps.runs == 2


def test_a_sweep_that_is_stopped_lets_go_of_the_lock(tmp_path: Path) -> None:
    sweeping, sweeps, _ = daily(tmp_path)
    sweeps.raises = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        tick(sweeping)
    held = lock_store(sweeps.home)
    assert held is not None
    os.close(held)

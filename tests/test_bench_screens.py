"""Each bench side's screen, served on that side's port while its run set runs."""

import asyncio
import dataclasses
import json
import os
from pathlib import Path

import pytest

from lamplighter.app.bench_commands import plan_experiment
from lamplighter.app.bench_run import run_experiment, run_loose
from lamplighter.app.bench_screen import screen_fault, serve_side
from lamplighter.app.single_instance import lock_store
from lamplighter.app.task_files import GATE
from lamplighter.app.training_server import Served
from lamplighter.bench import HARNESS
from lamplighter.core import ScreenSettings
from lamplighter.ports import Failure
from tests.bench_kit import Bench
from tests.fake_clock import FakeClock
from tests.server_kit import Port
from tests.test_server_check import made_up_home

NAME = "made-up"
WEIGHTS = "1" * 64
BASELINE_ADAPTER = "2" * 64
CANDIDATE_ADAPTER = "3" * 64
SCREEN = ScreenSettings(
    enabled=True,
    server="mlx-lm 0.32.2",
    server_dir="~/lamplighter-models/screen/env",
    weights_sha256=WEIGHTS,
    adapter_sha256=BASELINE_ADAPTER,
    yes_token_id=9454,
    threshold_ppm=250_000,
    concurrency=3,
    max_ms=20_000,
)


def screen_table(adapter: str, enabled: bool = True) -> str:
    return f"""
[screen]
enabled = {"true" if enabled else "false"}
server = "mlx-lm 0.32.2"
server_dir = "~/lamplighter-models/screen/env"
weights_sha256 = "{WEIGHTS}"
adapter_sha256 = "{adapter}"
yes_token_id = 9454
threshold_ppm = 250_000
concurrency = 4
max_ms = 20_000
"""


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    found = Bench(tmp_path)
    # The port each job runs while the fake serves, in order.
    found.jobs.when_run = lambda job: found.ports_at_run.append(found.serving)
    return found


def _screened(bench: Bench, baseline: str, candidate: str) -> None:
    with bench.baseline.open("a") as file:
        file.write(baseline)
    with bench.candidate.open("a") as file:
        file.write(candidate)


def _experiment(bench: Bench) -> int:
    planned = asyncio.run(
        plan_experiment(
            bench.parts(),
            NAME,
            bench.baseline,
            (bench.baseline, bench.candidate),
            "dev",
            "",
        )
    )
    assert planned == 0
    return asyncio.run(run_experiment(bench.parts(), NAME, bench.baseline))


def _loose(bench: Bench, harness: str) -> int:
    parts = bench.parts()
    return asyncio.run(
        run_loose(parts, "made-up-loose", harness, (), bench.baseline, "", GATE)
    )


# The bench's two sides.


def test_each_side_runs_while_its_own_screen_is_served_on_its_port(
    bench: Bench,
) -> None:
    _screened(bench, screen_table(BASELINE_ADAPTER), screen_table(CANDIDATE_ADAPTER))
    assert _experiment(bench) == 0
    assert bench.served == [(9943, BASELINE_ADAPTER), (9944, CANDIDATE_ADAPTER)]
    assert bench.ports_at_run == [9943, 9944]


def test_a_side_whose_screen_is_off_runs_with_none_served(bench: Bench) -> None:
    off = screen_table(BASELINE_ADAPTER, enabled=False)
    _screened(bench, off, screen_table(CANDIDATE_ADAPTER))
    # A screen that is off is not checked: the side runs whatever it names.
    bench.screen_faults = {9943: "A made-up stale adapter."}
    assert _experiment(bench) == 0
    assert bench.served == [(9944, CANDIDATE_ADAPTER)]
    assert bench.ports_at_run == [None, 9944]


def test_a_screen_that_cannot_be_served_stops_the_side_before_its_job(
    bench: Bench,
) -> None:
    _screened(bench, screen_table(BASELINE_ADAPTER), "")
    bench.server_fails = Failure("unavailable", "none", "No made-up server.", "test")
    assert _experiment(bench) == 1
    assert "No made-up server." in bench.said()
    assert bench.jobs.jobs == []
    assert bench.kinds() == [("plan", NAME, ""), ("start", NAME, "baseline")]


def test_a_side_whose_screen_could_not_be_served_is_refused_before_its_start(
    bench: Bench,
) -> None:
    _screened(bench, screen_table(BASELINE_ADAPTER), screen_table(CANDIDATE_ADAPTER))
    bench.screen_faults = {9944: "A made-up stale adapter."}
    assert _experiment(bench) == 1
    assert "A made-up stale adapter." in bench.said()
    assert bench.kinds() == [
        ("plan", NAME, ""),
        ("start", NAME, "baseline"),
        ("run_set", NAME, "baseline"),
    ]
    assert bench.ports_at_run == [9943]


def test_a_loose_run_set_whose_screen_could_not_be_served_runs_nothing(
    bench: Bench,
) -> None:
    _screened(bench, screen_table(BASELINE_ADAPTER), "")
    bench.screen_faults = {9943: "A made-up stale adapter."}
    assert _loose(bench, HARNESS) == 1
    assert "A made-up stale adapter." in bench.said()
    assert bench.jobs.jobs == []
    assert bench.served == []


def test_a_loose_harness_run_set_is_served_on_the_baseline_port(
    bench: Bench,
) -> None:
    _screened(bench, screen_table(BASELINE_ADAPTER), "")
    assert _loose(bench, HARNESS) == 0
    assert bench.served == [(9943, BASELINE_ADAPTER)]
    assert bench.ports_at_run == [9943]


def test_harbors_own_agents_are_never_served_a_screen(bench: Bench) -> None:
    _screened(bench, screen_table(BASELINE_ADAPTER), "")
    bench.record = lambda job, task, n: None
    assert _loose(bench, "terminus-2") == 0
    assert bench.served == []


# The server itself.


def test_the_screen_is_served_while_the_run_set_runs_and_stopped_after(
    tmp_path: Path,
) -> None:
    port = Port(tmp_path)

    async def run() -> int:
        assert port.still_running()
        return 7

    home = tmp_path / "home"
    found = asyncio.run(serve_side(home, port.server, FakeClock(), 9943, SCREEN, run))
    assert found == 7
    assert port.entered == [(Served(WEIGHTS, BASELINE_ADAPTER, 9454), 9943, 3)]
    assert port.words.read_text().split() == ["9943", WEIGHTS, BASELINE_ADAPTER, "3"]
    assert not port.still_running()


def test_a_port_another_bench_run_serves_on_is_refused(tmp_path: Path) -> None:
    port = Port(tmp_path)
    home = tmp_path / "home"
    held = lock_store(home / "bench" / "9943")
    assert held is not None
    ran: list[int] = []

    async def run() -> int:
        ran.append(1)
        return 0

    found = asyncio.run(serve_side(home, port.server, FakeClock(), 9943, SCREEN, run))
    os.close(held)
    assert isinstance(found, Failure)
    assert found.message == "Another bench run serves a screen on port 9943."
    assert ran == []
    assert not port.words.exists()


def test_a_run_set_that_is_stopped_still_stops_the_server_and_frees_the_port(
    tmp_path: Path,
) -> None:
    port = Port(tmp_path)
    home = tmp_path / "home"

    async def run() -> int:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        asyncio.run(serve_side(home, port.server, FakeClock(), 9943, SCREEN, run))
    assert not port.still_running()
    held = lock_store(home / "bench" / "9943")
    assert held is not None
    os.close(held)


# What is checked before a side starts.


def test_a_screen_whose_base_and_adapter_are_whole_can_be_served(
    tmp_path: Path,
) -> None:
    home, base, adapter = made_up_home(tmp_path)
    screen = _at(home, base, adapter)
    assert screen_fault(home, 9943, screen) is None


def test_a_screen_served_from_another_folder_is_refused(tmp_path: Path) -> None:
    home, base, adapter = made_up_home(tmp_path)
    screen = dataclasses.replace(_at(home, base, adapter), server_dir=str(tmp_path))
    fault = screen_fault(home, 9943, screen)
    assert fault is not None and "so no trial would find one" in fault


def test_a_screen_the_start_script_would_refuse_is_refused(tmp_path: Path) -> None:
    home, base, adapter = made_up_home(tmp_path)
    manifest = home / "adapters" / adapter / "manifest.json"
    manifest.write_text(
        json.dumps({"base": base, "stale": True, "stale_why": "made up"})
    )
    fault = screen_fault(home, 9943, _at(home, base, adapter))
    assert fault == f"The adapter {adapter} is stale: made up"


def _at(home: Path, base: str, adapter: str) -> ScreenSettings:
    return dataclasses.replace(
        SCREEN,
        server_dir=str(home / "env"),
        weights_sha256=base,
        adapter_sha256=adapter,
    )


def test_the_port_is_free_for_the_next_run_once_a_run_ends(tmp_path: Path) -> None:
    port = Port(tmp_path)
    home = tmp_path / "home"

    async def run() -> int:
        return 0

    for _ in range(2):
        found = asyncio.run(
            serve_side(home, port.server, FakeClock(), 9944, SCREEN, run)
        )
        assert found == 0
    assert [entered[1] for entered in port.entered] == [9944, 9944]

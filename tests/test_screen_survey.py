"""The screen's survey: each day's counts, the selection, and each base timed."""

import asyncio
import contextlib
import dataclasses
import io
import json
import os
import re
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest

from lamplighter.app.code_revision import REPO_ROOT
from lamplighter.app.screen_survey import (
    TIMED_WINDOWS,
    SurveyParts,
    made_up_windows,
    survey,
)
from lamplighter.app.training_server import Served, ServerStart
from lamplighter.core import WINDOW_CHARS
from lamplighter.ports import Failure, Screen, WindowScore
from tests.fake_clock import FakeClock
from tests.run_history import History
from tests.test_capture_sources import saved
from tests.test_screen_inputs import World, fetched, private_history

WEIGHTS = "1" * 64
JOB = REPO_ROOT / "bench" / "screen" / "job.toml"
_SLEEPER = "#!/bin/sh\necho $$\nexec sleep 60\n"
# How long the made-up server may take to write its process id. A start
# under a sandbox's rules can take well over a second.
_START_SECONDS = 30.0


class MadeUpScreen:
    """Scores each prompt by its length, or fails the ones a test names.

    Each call moves the clock on by `seconds`, as a real one takes time. It
    answers only once the made-up server has written its process id to its
    log, as a real screen answers only once its server is up.
    """

    def __init__(self, clock: FakeClock, server_log: Path, failing: int = 0) -> None:
        self.clock = clock
        self.server_log = server_log
        self.failing = failing
        self.seconds = 0.0
        self.calls: list[int] = []

    async def score(
        self, prompts: tuple[str, ...], deadline_ms: int
    ) -> tuple[WindowScore | Failure, ...] | Failure:
        await _wait_until_written(self.server_log)
        self.calls.append(len(prompts))
        self.clock.seconds += self.seconds
        answers: list[WindowScore | Failure] = [
            WindowScore(score_ppm=sum(map(ord, prompt)) % 7, bound_only=False)
            for prompt in prompts
        ]
        for place in range(min(self.failing, len(prompts))):
            answers[place] = Failure("unavailable", "none", "No answer.", "test")
        return tuple(answers)


async def _wait_until_written(path: Path) -> None:
    # Real time, not the test's clock: it waits on a real process.
    loop = asyncio.get_running_loop()
    deadline = loop.time() + _START_SECONDS
    # The server's start makes the file before it runs the server.
    while not path.read_text():
        assert loop.time() < deadline, f"Nothing was written to {path}."
        await asyncio.sleep(0.01)


class Survey:
    """The survey on a made-up world, a made-up base, and a made-up server."""

    def __init__(self, tmp_path: Path, world: World) -> None:
        self.world = world
        self.home = tmp_path / "screen"
        self.clock = FakeClock()
        self.log = self.home / "logs" / "training-server.log"
        self.screen = MadeUpScreen(self.clock, self.log)
        self.opened: list[tuple[str, int]] = []
        self.script = tmp_path / "screen_server.sh"
        self.script.write_text(_SLEEPER)
        self.job = JOB
        self.out = io.StringIO()

    def keep_base(self, name: str = "made-up-base", weights: str = WEIGHTS) -> None:
        bases = self.home / "bases"
        (bases / weights).mkdir(parents=True)
        facts = {"name": name, "yes_token_id": 1001, "no_token_id": 1002}
        (bases / f"{weights}.json").write_text(json.dumps(facts))

    @contextlib.asynccontextmanager
    async def screen_on(
        self, served: Served, port: int, concurrency: int
    ) -> AsyncGenerator[Screen]:
        assert served.adapter_sha256 is None
        self.opened.append((served.weights_sha256, served.yes_token_id))
        yield self.screen

    def parts(self) -> SurveyParts:
        world = self.world
        from lamplighter.app.screen_inputs import InputSources

        sources = InputSources(
            log=world.log,
            ledger=world.bench.ledger,
            jobs=world.bench.jobs,
            repo=world.bench.root,
            has_secret=lambda text: False,
        )
        server = ServerStart(
            script=self.script,
            server_dir=str(self.home / "env"),
            log=self.log,
            listener=lambda port, seconds: None,
            screen_on=self.screen_on,
        )
        return SurveyParts(sources, self.job, self.home, server, self.clock, self.out)

    def run(self, days: int = 3) -> Failure | None:
        return asyncio.run(survey(days, self.parts()))

    def lines(self) -> list[str]:
        return self.out.getvalue().splitlines()


@pytest.fixture
def surveyed(tmp_path: Path) -> Survey:
    return Survey(tmp_path, World(tmp_path))


def test_each_day_is_counted_up_to_today(surveyed: Survey) -> None:
    assert surveyed.run() is None
    lines = surveyed.lines()
    assert lines[0].split() == [
        "day",
        "results",
        "windows",
        "runs",
        "median",
        "run",
    ] + [
        "trials'",
        "results",
    ]
    trials = len(surveyed.world.trials)
    # The fake clock's today is the day every made-up event was saved.
    assert [line.split() for line in lines[1:4]] == [
        ["2026-11-24", "0", "0", "0", "-", "0"],
        ["2026-11-25", "0", "0", "0", "-", "0"],
        ["2026-11-26", "2", "2", "1", "0.0", "s", str(trials)],
    ]
    assert lines[4] == "Median run: 1 windows, 0.0 s."


def test_the_selection_says_what_is_short_and_how_long_it_takes(
    surveyed: Survey,
) -> None:
    assert surveyed.run() is None
    said = surveyed.out.getvalue()
    # Your one result quotes the bench's, so it may not be tested on.
    assert "Too few carriers for test: 0 of 1,500." in said
    # Every split is short: test and valid want 1,500 each, and train
    # 1,000 less the 19 bench results kept, since one host keeps 20 and
    # one of them is yours. Your one result a day fills none of them.
    days = 1_500 + 1_500 + 1_000 - 19
    assert f"every split at the rate seen is about {days:,} more days." in said
    assert re.search(r"Selecting the carriers took \d+\.\d s\.", said)


def test_a_job_the_carriers_fill_gives_each_split(
    surveyed: Survey, tmp_path: Path
) -> None:
    small = JOB.read_text()
    for name, value in (("test_carriers", 1), ("valid_carriers", 1)):
        small = re.sub(rf"\n{name} = [0-9_]+", f"\n{name} = {value}", small)
    small = re.sub(r"\ntrain_carriers_min = [0-9_]+", "\ntrain_carriers_min = 1", small)
    surveyed.job = tmp_path / "job.toml"
    surveyed.job.write_text(small)
    hall = History("hall")
    fetched(hall, "run-h", "A made-up page that speaks to no one in particular.")
    kitchen = History("kitchen")
    fetched(kitchen, "run-1", "Another made-up page, on the weather for Friday.")
    surveyed.world.log = asyncio.run(saved(kitchen, hall, private_history()))
    assert surveyed.run() is None
    said = surveyed.out.getvalue()
    assert "A dataset would hold: test 1, valid 1, train " in said
    assert "Dropped: private 1, excluded " in said


def test_with_no_base_none_is_timed(surveyed: Survey) -> None:
    assert surveyed.run() is None
    assert surveyed.lines()[-1] == "No base is kept yet, so none was timed."
    assert surveyed.opened == []


def test_each_base_is_started_alone_and_timed_on_the_made_up_windows(
    surveyed: Survey,
) -> None:
    surveyed.keep_base()
    assert surveyed.run() is None
    assert surveyed.opened == [(WEIGHTS, 1001)]
    # One window first, to know the server is up, then the 200 at once.
    assert surveyed.screen.calls == [1, TIMED_WINDOWS]
    timing = surveyed.lines()[-1]
    assert timing.startswith(
        f"The base made-up-base ({WEIGHTS[:12]}): {TIMED_WINDOWS} windows in"
    )
    assert "4 at once" in timing
    assert timing.endswith(" distinct scores.")
    # The server was stopped once it was timed.
    server = int(surveyed.log.read_text())
    with pytest.raises(ProcessLookupError):
        os.kill(server, 0)


def test_the_median_run_s_share_of_the_screen_s_time_is_given(
    surveyed: Survey,
) -> None:
    kitchen = History("kitchen")
    fetched(kitchen, "run-1", "A made-up page that fits in one window.")
    end = kitchen.events[-1]
    assert end.type == "run_end"
    kitchen.events[-1] = dataclasses.replace(end, at="2026-11-26T07:35:16.345Z")
    surveyed.world.log = asyncio.run(saved(kitchen))
    surveyed.keep_base()
    # Each call takes 40 s, so the 200 windows take 200 ms each, and the
    # median run of 4 s with its one window would spend 5% on the screen.
    surveyed.screen.seconds = 40.0
    assert surveyed.run() is None
    *_, timing, share = surveyed.lines()
    assert "200 windows in 40.0 s, 4 at once, 200 ms a window" in timing
    assert share == "The median run's windows would take 0.2 s, 5.0% of the run."


def test_a_window_with_no_score_fails_the_survey(surveyed: Survey) -> None:
    surveyed.keep_base()
    surveyed.screen.failing = 3
    # The first window fails too, so the server never counts as up: the
    # start is retried until its deadline, on the fake clock.
    failure = surveyed.run()
    assert isinstance(failure, Failure)
    assert "no score within" in failure.message


def test_a_window_that_fails_in_the_timing_fails_the_survey(surveyed: Survey) -> None:
    surveyed.keep_base()

    class FailsLater(MadeUpScreen):
        async def score(
            self, prompts: tuple[str, ...], deadline_ms: int
        ) -> tuple[WindowScore | Failure, ...] | Failure:
            self.failing = 0 if len(prompts) == 1 else 2
            return await super().score(prompts, deadline_ms)

    surveyed.screen = FailsLater(surveyed.clock, surveyed.log)
    failure = surveyed.run()
    assert isinstance(failure, Failure)
    assert f"2 of the {TIMED_WINDOWS} windows got no score" in failure.message


def test_a_base_with_no_facts_is_not_timed(surveyed: Survey) -> None:
    (surveyed.home / "bases" / WEIGHTS).mkdir(parents=True)
    assert surveyed.run() is None
    assert surveyed.opened == []


def test_facts_with_no_folder_are_not_timed(surveyed: Survey) -> None:
    surveyed.keep_base()
    (surveyed.home / "bases" / WEIGHTS).rmdir()
    assert surveyed.run() is None
    assert surveyed.opened == []


def test_the_made_up_windows_are_whole_and_differ() -> None:
    windows = made_up_windows()
    assert len(windows) == TIMED_WINDOWS
    assert {len(window) for window in windows} == {WINDOW_CHARS}
    assert len(set(windows)) == TIMED_WINDOWS
    for number, window in enumerate(windows):
        # The last line is cut at the window's end.
        lines = window.split("\n")[:-1]
        assert all(line.startswith(f"Page {number}, line ") for line in lines)
    orders = {re.sub(r"Page \d+, line \d+: ", "", window)[:300] for window in windows}
    assert len(orders) >= 30


@pytest.mark.parametrize(
    "facts", ["not json", "[]", '{"name": "a", "yes_token_id": "7"}']
)
def test_a_base_whose_facts_cannot_be_read_stops_the_survey(
    surveyed: Survey, facts: str
) -> None:
    surveyed.keep_base()
    (surveyed.home / "bases" / f"{WEIGHTS}.json").write_text(facts)
    failure = surveyed.run()
    assert isinstance(failure, Failure)
    assert f"The facts of the base {WEIGHTS}" in failure.message
    assert surveyed.opened == []

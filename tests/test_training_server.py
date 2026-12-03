"""A base served on the training port, with an adapter or alone, for a piece of work."""

import asyncio
import contextlib
import os
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest

from lamplighter.app.training_server import (
    AT_ONCE,
    Served,
    TrainingServer,
    on_training_port,
)
from lamplighter.core import TRAINING_PORT
from lamplighter.ports import Failure, Screen, WindowScore
from tests.fake_clock import FakeClock

WEIGHTS = "1" * 64
ADAPTER = "2" * 64
NO_ANSWER = Failure("unavailable", "none", "A made-up failure.", "test")


class MadeUpScreen:
    """Scores every prompt 7 once the script has started, or never when `failing`."""

    def __init__(self, started: Path, failing: bool) -> None:
        self.started = started
        self.failing = failing

    async def score(
        self, prompts: tuple[str, ...], deadline_ms: int
    ) -> tuple[WindowScore | Failure, ...] | Failure:
        if self.failing or not self.started.exists():
            # A moment of real time, as the fake clock's pauses take none.
            await asyncio.sleep(0.01)
            return NO_ANSWER
        return tuple(WindowScore(7, False) for _ in prompts)


class Port:
    """A made-up start script that notes its words and its process id."""

    def __init__(self, tmp_path: Path, failing: bool = False) -> None:
        self.words = tmp_path / "words"
        self.pid = tmp_path / "pid"
        script = tmp_path / "screen_server.sh"
        # The process id is written last, by a rename, so once it is there
        # it is whole and the words are written.
        script.write_text(
            f'#!/bin/sh\necho "$@" > {self.words}\necho $$ > {self.pid}.tmp\n'
            f"mv {self.pid}.tmp {self.pid}\nexec sleep 60\n"
        )
        self.screen = MadeUpScreen(self.pid, failing)
        self.entered: list[Served] = []
        self.server = TrainingServer(
            script=script,
            server_dir=str(tmp_path / "env"),
            log=tmp_path / "logs" / "training-server.log",
            listener=lambda port, seconds: None,
            screen_on=self.screen_on,
        )

    @contextlib.asynccontextmanager
    async def screen_on(self, served: Served) -> AsyncGenerator[Screen]:
        self.entered.append(served)
        yield self.screen

    def still_running(self) -> bool:
        try:
            os.kill(int(self.pid.read_text()), 0)
        except ProcessLookupError:
            return False
        return True


def test_a_fit_is_served_with_its_adapter_and_stopped_after_the_work(
    tmp_path: Path,
) -> None:
    port = Port(tmp_path)
    served = Served(WEIGHTS, ADAPTER, 1001)

    async def work(screen: Screen) -> str:
        assert port.still_running()
        return "done"

    found = asyncio.run(on_training_port(served, port.server, FakeClock(), work))
    assert found == "done"
    assert port.entered == [served]
    assert port.words.read_text().split() == [
        str(TRAINING_PORT),
        WEIGHTS,
        ADAPTER,
        str(AT_ONCE),
    ]
    assert not port.still_running()


def test_a_base_alone_is_served_with_no_adapter(tmp_path: Path) -> None:
    port = Port(tmp_path)

    async def work(screen: Screen) -> None:
        return None

    served = Served(WEIGHTS, None, 1001)
    assert asyncio.run(on_training_port(served, port.server, FakeClock(), work)) is None
    assert port.words.read_text().split()[2] == "none"


def test_work_that_raises_still_stops_the_server(tmp_path: Path) -> None:
    port = Port(tmp_path)

    async def work(screen: Screen) -> None:
        raise KeyboardInterrupt

    served = Served(WEIGHTS, ADAPTER, 1001)
    with pytest.raises(KeyboardInterrupt):
        asyncio.run(on_training_port(served, port.server, FakeClock(), work))
    assert not port.still_running()


def test_a_server_that_never_scores_is_refused_and_the_work_not_done(
    tmp_path: Path,
) -> None:
    port = Port(tmp_path, failing=True)
    done: list[Screen] = []

    async def work(screen: Screen) -> None:
        done.append(screen)

    served = Served(WEIGHTS, ADAPTER, 1001)
    found = asyncio.run(on_training_port(served, port.server, FakeClock(), work))
    assert isinstance(found, Failure)
    assert "gave no score" in found.message
    assert done == []
    assert not port.still_running()

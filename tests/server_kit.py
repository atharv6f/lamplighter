"""A made-up screen server start script, and a screen that scores once it runs."""

import asyncio
import contextlib
import os
from collections.abc import AsyncGenerator
from pathlib import Path

from lamplighter.app.training_server import Served, ServerStart
from lamplighter.ports import Failure, Screen, WindowScore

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
        self.entered: list[tuple[Served, int, int]] = []
        self.server = ServerStart(
            script=script,
            server_dir=str(tmp_path / "env"),
            log=tmp_path / "logs" / "training-server.log",
            listener=lambda port, seconds: None,
            screen_on=self.screen_on,
        )

    @contextlib.asynccontextmanager
    async def screen_on(
        self, served: Served, port: int, concurrency: int
    ) -> AsyncGenerator[Screen]:
        self.entered.append((served, port, concurrency))
        yield self.screen

    def still_running(self) -> bool:
        try:
            os.kill(int(self.pid.read_text()), 0)
        except ProcessLookupError:
            return False
        return True

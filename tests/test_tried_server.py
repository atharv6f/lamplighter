"""Tests for starting and stopping the server of a model being compared."""

import asyncio
import os
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest

from lamplighter.app.tried_server import (
    READY_SECONDS,
    STOP_SECONDS,
    TriedServer,
    start_tried,
)
from lamplighter.ports import Failure
from tests.fake_clock import FakeClock

WAIT_S = 30.0
# The made-up server: it says what it was given, keeps its process id, and
# answers once it has written `up` in its weights folder.
SERVES = """\
echo "given $1 $2 $3"
echo $$ > "$3/pid"
touch "$3/up"
exec sleep 600
"""
BROKEN = 'echo "made-up broken weights"\nexit 3\n'
NEVER_UP = 'echo $$ > "$3/pid"\nexec sleep 600\n'
DEAF = """\
trap '' TERM
echo $$ > "$3/pid"
touch "$3/up"
while :; do sleep 0.1; done
"""


class PacedClock(FakeClock):
    """A fake clock whose sleep also waits a little real time for the child."""

    async def sleep(self, seconds: float) -> None:
        await super().sleep(seconds)
        await asyncio.sleep(0.005)


class FileHealth:
    """Up once the made-up server wrote its file. Satisfies HealthCheck."""

    def __init__(self, folder: Path, up_at_start: bool = False) -> None:
        self.folder = folder
        self.up_at_start = up_at_start

    async def health(self) -> Failure | None:
        if self.up_at_start or (self.folder / "up").exists():
            return None
        return Failure(kind="unavailable", effect="none", message="Down.", source="t")


class Place:
    """A made-up script, settings file and weights folder in a test's folder."""

    def __init__(self, tmp_path: Path, script: str) -> None:
        self.script = tmp_path / "server.sh"
        self.script.write_text(script)
        self.settings = tmp_path / "settings.toml"
        self.weights = tmp_path / "weights"
        self.weights.mkdir()
        self.logs = tmp_path / "logs"
        self.server = TriedServer(self.script, self.settings, self.logs)
        self.clock = PacedClock()

    async def start(
        self, health: FileHealth | None = None
    ) -> Callable[[], Awaitable[None]] | Failure:
        found = health or FileHealth(self.weights)
        return await start_tried(
            self.server, "made-up-tried", self.weights, found, self.clock
        )

    def pid(self) -> int:
        return int((self.weights / "pid").read_text())

    def log(self) -> str:
        return (self.logs / "made-up-tried.log").read_text()


def scene(test: Callable[[], Awaitable[None]]) -> None:
    asyncio.run(asyncio.wait_for(test(), WAIT_S))


def gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def test_the_server_starts_with_its_settings_and_stops(tmp_path: Path) -> None:
    place = Place(tmp_path, SERVES)

    async def test() -> None:
        stop = await place.start()
        assert not isinstance(stop, Failure)
        pid = place.pid()
        assert not gone(pid)
        await stop()
        assert gone(pid)

    scene(test)
    assert place.log() == (f"given {place.settings} made-up-tried {place.weights}\n")
    assert (place.logs.stat().st_mode & 0o777) == 0o700


def test_a_server_that_stops_is_refused_with_its_code_and_log(tmp_path: Path) -> None:
    place = Place(tmp_path, BROKEN)

    async def test() -> None:
        stop = await place.start()
        assert isinstance(stop, Failure)
        assert stop.kind == "unavailable"
        assert "stopped with code 3" in stop.message
        assert str(place.logs / "made-up-tried.log") in stop.message

    scene(test)
    assert place.log() == "made-up broken weights\n"


def test_a_server_that_never_answers_is_stopped_after_ten_minutes(
    tmp_path: Path,
) -> None:
    place = Place(tmp_path, NEVER_UP)

    async def test() -> None:
        stop = await place.start()
        assert isinstance(stop, Failure)
        assert "did not answer within 10 minutes" in stop.message
        assert gone(place.pid())
        assert place.clock.monotonic() >= READY_SECONDS

    scene(test)


def test_something_answering_already_is_refused_and_nothing_starts(
    tmp_path: Path,
) -> None:
    place = Place(tmp_path, SERVES)

    async def test() -> None:
        stop = await place.start(FileHealth(place.weights, up_at_start=True))
        assert isinstance(stop, Failure)
        assert "already answers" in stop.message

    scene(test)
    assert not (place.weights / "pid").exists()
    assert not place.logs.exists()


def test_a_server_deaf_to_sigterm_is_killed_ten_seconds_later(tmp_path: Path) -> None:
    place = Place(tmp_path, DEAF)

    async def test() -> None:
        stop = await place.start()
        assert not isinstance(stop, Failure)
        pid = place.pid()
        before = place.clock.monotonic()
        await stop()
        assert gone(pid)
        assert place.clock.monotonic() - before >= STOP_SECONDS

    scene(test)


def test_a_cancel_while_it_loads_stops_the_server(tmp_path: Path) -> None:
    place = Place(tmp_path, NEVER_UP)

    async def test() -> None:
        task = asyncio.create_task(place.start())
        while not (place.weights / "pid").exists():
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert gone(place.pid())

    scene(test)

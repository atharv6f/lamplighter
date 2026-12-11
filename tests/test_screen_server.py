"""Starting a screen server as a child: the port freed first, a first score, a stop.

The start script is a made-up one that notes its words and sleeps, so the
test can see what it was given and that a stop ends it.
"""

import asyncio
import os
import subprocess
from pathlib import Path

import pytest

from lamplighter.app.screen_server import (
    FIRST_SCORE_SECONDS,
    ServerLine,
    ServerParts,
    start_server,
    stop_server,
)
from lamplighter.ports import Failure
from tests.fake_clock import FakeClock

LINE = ServerLine(9945, "1" * 64, None, 4)
NOT_YET = Failure("unavailable", "none", "No server yet.", "test")
_SLEEPER = """#!/bin/sh
echo "started with: $*"
exec sleep 60
"""


class Port:
    """A made-up port: who listens on it, as `lsof` and `ps` would tell."""

    def __init__(self) -> None:
        self.holder: subprocess.Popen[bytes] | None = None
        self.line = ""

    def listener(self, port: int, seconds: float) -> tuple[int, str] | None:
        if self.holder is None:
            return None
        try:
            self.holder.wait(seconds)
        except subprocess.TimeoutExpired:
            return self.holder.pid, self.line
        return None


class Tries:
    """A first score that fails a few times, then scores, or never does."""

    def __init__(self, failures: int | None) -> None:
        self.failures = failures
        self.asked: list[float] = []

    async def __call__(self, seconds: float) -> Failure | None:
        self.asked.append(seconds)
        # A real try takes a moment, in which the server goes on starting.
        await asyncio.sleep(0.01)
        if self.failures is None or len(self.asked) <= self.failures:
            return NOT_YET
        return None


def made_up_parts(
    tmp_path: Path, port: Port, tries: Tries, script: str = _SLEEPER
) -> ServerParts:
    start = tmp_path / "screen_server.sh"
    start.write_text(script)
    return ServerParts(
        script=start,
        server_dir=str(tmp_path / "env"),
        log=tmp_path / "logs" / "server.log",
        listener=port.listener,
        first_score=tries,
        clock=FakeClock(),
    )


def started(parts: ServerParts) -> subprocess.Popen[bytes] | Failure:
    return asyncio.run(start_server(LINE, parts))


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_a_server_is_given_once_it_scores_and_a_stop_ends_it(tmp_path: Path) -> None:
    tries = Tries(failures=2)
    parts = made_up_parts(tmp_path, Port(), tries)
    child = started(parts)
    assert isinstance(child, subprocess.Popen)
    assert len(tries.asked) == 3
    stop_server(child, 10.0)
    assert child.returncode is not None
    assert not alive(child.pid)
    said = parts.log.read_text()
    assert said == f"started with: 9945 {'1' * 64} none 4\n"


def test_an_adapter_is_named_by_its_hash(tmp_path: Path) -> None:
    parts = made_up_parts(tmp_path, Port(), Tries(failures=0))
    child = asyncio.run(start_server(ServerLine(9945, "1" * 64, "2" * 64, 2), parts))
    assert isinstance(child, subprocess.Popen)
    stop_server(child, 10.0)
    assert f"{'2' * 64} 2" in parts.log.read_text()


def test_a_server_left_by_a_kill_is_stopped_first(tmp_path: Path) -> None:
    port = Port()
    program = tmp_path / "env" / "bin" / "python"
    program.parent.mkdir(parents=True)
    program.write_text(_SLEEPER)
    program.chmod(0o755)
    port.holder = subprocess.Popen([str(program)], stdout=subprocess.DEVNULL)
    port.line = f"{program} -m mlx_lm.server --port 9945"
    child = started(made_up_parts(tmp_path, port, Tries(failures=0)))
    assert isinstance(child, subprocess.Popen)
    stop_server(child, 10.0)
    assert port.holder.returncode is not None


def test_a_program_from_elsewhere_is_left_alone(tmp_path: Path) -> None:
    port = Port()
    port.holder = subprocess.Popen(["/bin/sleep", "60"])
    port.line = "/bin/sleep 60"
    tries = Tries(failures=0)
    try:
        failure = started(made_up_parts(tmp_path, port, tries))
        assert isinstance(failure, Failure)
        assert "held by /bin/sleep, which is no screen server" in failure.message
        assert port.holder.poll() is None
        assert tries.asked == []
    finally:
        port.holder.kill()
        port.holder.wait()


def test_a_server_that_stops_is_refused_with_its_log(tmp_path: Path) -> None:
    parts = made_up_parts(tmp_path, Port(), Tries(None), "#!/bin/sh\nexit 3\n")
    failure = started(parts)
    assert isinstance(failure, Failure)
    assert "stopped with code 3" in failure.message
    assert str(parts.log) in failure.message


def test_a_server_with_no_score_in_time_is_stopped_and_refused(
    tmp_path: Path,
) -> None:
    tries = Tries(None)
    parts = made_up_parts(
        tmp_path, Port(), tries, "#!/bin/sh\necho $$\nexec sleep 60\n"
    )
    failure = started(parts)
    assert isinstance(failure, Failure)
    assert not alive(int(parts.log.read_text()))
    assert f"no score within {FIRST_SCORE_SECONDS:.0f} seconds" in failure.message
    assert isinstance(parts.clock, FakeClock)
    assert parts.clock.seconds >= FIRST_SCORE_SECONDS
    assert all(seconds <= 5.0 for seconds in tries.asked)


def test_a_cancelled_start_leaves_no_server(tmp_path: Path) -> None:
    script = "#!/bin/sh\necho $$\nexec sleep 60\n"
    parts = made_up_parts(tmp_path, Port(), Tries(None), script)

    async def scene() -> int:
        task = asyncio.ensure_future(start_server(LINE, parts))
        # Let it start the child, then cancel while it waits for a score.
        while not parts.log.exists() or not parts.log.read_text():
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return int(parts.log.read_text())

    pid = asyncio.run(scene())
    assert not alive(pid)


def test_a_stop_reaches_what_the_script_started_and_kills_what_holds_on(
    tmp_path: Path,
) -> None:
    # The script starts a child of its own, as `uv run` does, then holds
    # on through a SIGTERM, so only the SIGKILL after the wait ends it.
    script = (
        "#!/bin/sh\nsleep 60 &\necho $!\ntrap '' TERM\nwhile :; do sleep 0.1; done\n"
    )
    parts = made_up_parts(tmp_path, Port(), Tries(failures=0), script)
    child = started(parts)
    assert isinstance(child, subprocess.Popen)
    stop_server(child, 0.5)
    assert child.returncode == -9
    assert not alive(int(parts.log.read_text()))


class Glance(Port):
    """A port looked at for a moment only, so a long wait on it stays short."""

    def listener(self, port: int, seconds: float) -> tuple[int, str] | None:
        return super().listener(port, min(seconds, 0.05))


def test_a_leftover_that_holds_on_through_sigterm_is_killed(tmp_path: Path) -> None:
    port = Glance()
    program = tmp_path / "env" / "bin" / "python"
    program.parent.mkdir(parents=True)
    program.write_text(
        "#!/bin/sh\ntrap '' TERM\necho ready\nwhile :; do sleep 0.1; done\n"
    )
    program.chmod(0o755)
    port.holder = subprocess.Popen([str(program)], stdout=subprocess.PIPE)
    # A SIGTERM sent before the shell has read its trap would end it. A
    # Mac starts the shell slowly enough for that to happen.
    assert port.holder.stdout is not None
    assert port.holder.stdout.readline() == b"ready\n"
    port.line = f"{program} -m mlx_lm.server --port 9945"
    child = started(made_up_parts(tmp_path, port, Tries(failures=0)))
    assert isinstance(child, subprocess.Popen)
    stop_server(child, 10.0)
    assert port.holder.returncode == -9


def test_a_leftover_that_will_not_stop_is_refused(tmp_path: Path) -> None:
    class Stuck(Port):
        # The port stays held whatever is sent, as by a process stuck in
        # the kernel.
        def listener(self, port: int, seconds: float) -> tuple[int, str] | None:
            return 999_999_999, self.line

    port = Stuck()
    port.line = f"{tmp_path / 'env' / 'bin' / 'python'} -m mlx_lm.server"
    tries = Tries(failures=0)
    failure = started(made_up_parts(tmp_path, port, tries))
    assert isinstance(failure, Failure)
    assert failure.message == "The screen server on port 9945 did not stop."
    assert tries.asked == []

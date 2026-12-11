"""The runner's own rules: the check that comes first, and how a kill sets the flags."""

import asyncio
import contextlib
import os
import signal
import threading
from datetime import datetime
from pathlib import Path

import pytest

from lamplighter.adapters import SystemClock
from lamplighter.adapters.command_run import run_command
from lamplighter.ports import ExecResult, Failure
from tests.contract.test_executor import is_alive_here as is_alive
from tests.fake_clock import START

PATH = {"PATH": "/usr/bin:/bin"}


async def nothing_to_check() -> Failure | None:
    return None


def test_a_failed_first_check_is_given_back_and_nothing_starts(tmp_path: Path) -> None:
    refusal = Failure("unavailable", "none", "made-up: no wall", "test")

    async def refuse() -> Failure | None:
        return refusal

    marker = tmp_path / "marker"
    result = asyncio.run(
        run_command(
            ("/usr/bin/touch", str(marker)),
            str(tmp_path),
            PATH,
            10_000,
            1_000,
            SystemClock(),
            refuse,
        )
    )
    assert result is refusal
    assert not marker.exists()


def test_a_cancel_during_the_first_check_does_not_reach_it_and_kills_at_once(
    tmp_path: Path,
) -> None:
    release = asyncio.Event()
    checked: list[str] = []

    async def slow_check() -> Failure | None:
        try:
            await release.wait()
        except asyncio.CancelledError:
            checked.append("cancelled")
            raise
        checked.append("ended")
        return None

    async def scene() -> ExecResult | Failure:
        call = asyncio.ensure_future(
            run_command(
                ("/bin/sleep", "30"),
                str(tmp_path),
                PATH,
                10_000,
                1_000,
                SystemClock(),
                slow_check,
            )
        )
        await asyncio.sleep(0.05)
        call.cancel()
        await asyncio.sleep(0.05)
        call.cancel()
        release.set()
        return await asyncio.wait_for(call, 5)

    result = asyncio.run(scene())
    assert checked == ["ended"]
    assert isinstance(result, ExecResult)
    assert result.cancelled and result.signal == signal.SIGKILL


class DeathAtTheLimit:
    """A clock whose time limit passes only once another signal has ended the command.

    The sleep holds the event loop while it signals and waits, so the loop
    has not yet seen the command end when the limit passes. That is the
    instant between a limit and the kill.
    """

    def __init__(self, pid_file: Path) -> None:
        self.pid_file = pid_file
        self.passed = False

    def monotonic(self) -> float:
        return 0.0

    def now(self) -> datetime:
        return START

    async def sleep(self, seconds: float) -> None:
        # Only the limit is the special instant. The runner's later waits,
        # such as the one before it sends a kill again, pass as time does.
        if self.passed:
            await asyncio.sleep(seconds)
            return
        self.passed = True
        while not self.pid_file.exists() or not self.pid_file.read_text():
            await asyncio.sleep(0.01)
        pid = int(self.pid_file.read_text())
        os.kill(pid, signal.SIGTERM)
        # Wait for the end without reaping, so the loop still has it to see.
        # Where a thread of asyncio's reaps at once, it is already gone.
        with contextlib.suppress(ChildProcessError):
            os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT)

    async def sleep_until(self, when: datetime) -> None:
        raise AssertionError("a command's limit is a length of time")


def test_a_command_that_a_limit_finds_dead_keeps_how_it_ended(tmp_path: Path) -> None:
    script = "echo $$ > pid; exec sleep 30"
    clock = DeathAtTheLimit(tmp_path / "pid")
    result = asyncio.run(
        run_command(
            ("/bin/sh", "-c", script),
            str(tmp_path),
            {"PATH": "/usr/bin:/bin"},
            10_000,
            1_000,
            clock,
            nothing_to_check,
        )
    )
    assert isinstance(result, ExecResult)
    assert (result.exit_code, result.signal) == (None, signal.SIGTERM)
    assert not result.timed_out and not result.cancelled


class _LoopEnds(Exception):
    """The test's own end of the loop, while a command still runs."""


def test_a_loop_that_shuts_down_during_a_command_kills_it_and_ends(
    tmp_path: Path,
) -> None:
    # The loop's shutdown cancels every task, the work's own as well as the
    # caller's. A runner that waited on the work then would wait for ever.
    pid, child = tmp_path / "pid", tmp_path / "child"
    # A child in the background, so the whole group must be killed.
    line = f"/bin/sleep 30 & echo $! > {child}; echo $$ > {pid}; wait"

    async def scene() -> None:
        asyncio.ensure_future(
            run_command(
                ("/bin/sh", "-c", line),
                str(tmp_path),
                PATH,
                60_000,
                1_000,
                SystemClock(),
                nothing_to_check,
            )
        )
        while not (pid.is_file() and pid.read_text()):
            await asyncio.sleep(0.01)
        raise _LoopEnds

    ended: list[str] = []

    def shut_down() -> None:
        with contextlib.suppress(_LoopEnds):
            asyncio.run(scene())
            return
        ended.append("ended")

    runner = threading.Thread(target=shut_down, daemon=True)
    runner.start()
    runner.join(timeout=10)
    assert ended == ["ended"]
    assert not is_alive(int(pid.read_text()))
    assert not is_alive(int(child.read_text()))


class FirstKillDropped:
    """A stand-in for `os.killpg` that drops the first SIGKILL and sends the rest.

    macOS can drop a SIGKILL and still report it sent, after the SIGSTOP
    before it has landed. The command is then left stopped, unless the kill
    is sent again.
    """

    def __init__(self) -> None:
        self.real = os.killpg
        self.dropped: list[int] = []

    def __call__(self, group: int, sent: int) -> None:
        if sent == signal.SIGKILL and not self.dropped:
            self.dropped.append(group)
            return
        self.real(group, sent)

    def clean_up(self) -> None:
        """Kill a group left stopped by a runner that did not kill it again."""
        for group in self.dropped:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                self.real(group, signal.SIGKILL)


def test_a_kill_that_the_system_drops_is_sent_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    killpg = FirstKillDropped()
    monkeypatch.setattr(os, "killpg", killpg)
    results: list[ExecResult | Failure] = []

    def run_to_the_limit() -> None:
        call = run_command(
            ("/bin/sleep", "30"),
            str(tmp_path),
            PATH,
            100,
            1_000,
            SystemClock(),
            nothing_to_check,
        )
        results.append(asyncio.run(call))

    # A thread, because a runner that waits for ever cannot be cancelled.
    runner = threading.Thread(target=run_to_the_limit, daemon=True)
    runner.start()
    runner.join(timeout=10)
    killpg.clean_up()
    assert killpg.dropped, "the stand-in saw no SIGKILL"
    assert results, "the runner still waits on a stopped command"
    (result,) = results
    assert isinstance(result, ExecResult)
    assert result.timed_out and result.signal == signal.SIGKILL


def test_a_loop_that_shuts_down_after_a_dropped_kill_still_kills(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The shutdown lands while the runner waits to send the kill again, so
    # the kill on the way out is the only one left to end the command.
    killpg = FirstKillDropped()
    monkeypatch.setattr(os, "killpg", killpg)
    pid = tmp_path / "pid"

    async def scene() -> None:
        asyncio.ensure_future(
            run_command(
                ("/bin/sh", "-c", f"echo $$ > {pid}; exec /bin/sleep 30"),
                str(tmp_path),
                PATH,
                100,
                1_000,
                SystemClock(),
                nothing_to_check,
            )
        )
        while not killpg.dropped:
            await asyncio.sleep(0.01)
        raise _LoopEnds

    with contextlib.suppress(_LoopEnds):
        asyncio.run(scene())
    try:
        assert not is_alive(int(pid.read_text()))
    finally:
        killpg.clean_up()

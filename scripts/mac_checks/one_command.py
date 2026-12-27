"""Runs one check's command, within its time limit, and says how it ended."""

import contextlib
import os
import signal
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

# What a check is given of the queue's own environment. Anything else, such
# as a model provider's key in the shell that started the queue, stays out.
# The Keychain can still be reached, so a check must not be one that calls a
# model.
KEPT = ("HOME", "LANG", "LOGNAME", "PATH", "SHELL", "TMPDIR", "USER")
# A gap between the two clocks shorter than this is their own drift.
SLEPT_AT_LEAST = 5.0

# The signals that stop the queue.
STOPS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


@dataclass(frozen=True)
class Clocks:
    """The two clocks that together show a sleep.

    `awake` stands still while the Mac sleeps and `wall` does not.
    """

    wall: Callable[[], float]
    awake: Callable[[], float]


@dataclass(frozen=True)
class Ended:
    """How a check ended: `passed`, `failed`, `stopped at its limit`.

    Or `could not run: ` and why, when its command never started.
    """

    outcome: str
    seconds: int
    slept_seconds: int


def environment(given: Mapping[str, str], added: Mapping[str, str]) -> dict[str, str]:
    """Give a check's environment: the few names it may have, and the added ones."""
    return {name: given[name] for name in KEPT if name in given} | dict(added)


def run_command(
    command: Sequence[str],
    folder: Path,
    limit_seconds: float,
    env: Mapping[str, str],
    output: Path,
    clocks: Clocks,
) -> Ended:
    """Run the command, with all it prints going to the output file."""
    wall, awake = clocks.wall(), clocks.awake()
    with output.open("wb") as file:
        running = subprocess.Popen(
            command,
            cwd=folder,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=file,
            stderr=subprocess.STDOUT,
            # A group of its own, apart from the queue's.
            process_group=0,
        )
        try:
            outcome = "passed" if running.wait(limit_seconds) == 0 else "failed"
        except subprocess.TimeoutExpired:
            outcome = "stopped at its limit"
        finally:
            # Also when the queue itself is stopped: a build left running
            # would write into the copy the next check gets.
            _stop_all(running)
    seconds = clocks.awake() - awake
    slept = clocks.wall() - wall - seconds
    return Ended(outcome, round(seconds), round(slept) if slept > SLEPT_AT_LEAST else 0)


def _stop_all(running: subprocess.Popen[bytes]) -> None:
    """End the command and everything it started.

    The Swift build puts each compiler in a group of its own, so ending the
    command's group leaves compilers writing. Each process is held still
    before the next look, so none starts another unseen.
    """
    # A second signal to the queue waits: it would leave them held for good.
    before = signal.pthread_sigmask(signal.SIG_BLOCK, STOPS)
    try:
        _end_family(running)
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, before)


def _end_family(running: subprocess.Popen[bytes]) -> None:
    family: set[int] = set()
    # A command that has ended has no children to find, and its number may
    # already be another's.
    found = {running.pid} if running.poll() is None else set[int]()
    while found:
        for pid in found:
            _signal(pid, signal.SIGSTOP)
        family |= found
        found = _children(family) - family
    for pid in family:
        _signal(pid, signal.SIGKILL)
    # What a command that ended by itself left in its group.
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(running.pid, signal.SIGKILL)
    running.wait()


def _signal(pid: int, number: signal.Signals) -> None:
    # One that ended since the look needs no signal.
    with contextlib.suppress(ProcessLookupError):
        os.kill(pid, number)


def _children(parents: set[int]) -> set[int]:
    listed = subprocess.run(
        ["ps", "-A", "-o", "pid=,ppid="], capture_output=True, text=True, check=True
    )
    pairs = (line.split() for line in listed.stdout.splitlines())
    return {int(pid) for pid, parent in pairs if int(parent) in parents}

"""Runs one check's command, within its time limit, and says how it ended."""

import contextlib
import os
import signal
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

# What a check is given of the queue's own environment. Anything else, such
# as a model provider's key in the shell that started the queue, stays out,
# so no check can spend money.
KEPT = ("HOME", "LANG", "LOGNAME", "PATH", "SHELL", "TMPDIR", "USER")
# A gap between the two clocks shorter than this is their own drift.
SLEPT_AT_LEAST = 5.0


@dataclass(frozen=True)
class Clocks:
    """The two clocks that together show a sleep.

    `awake` stands still while the Mac sleeps and `wall` does not.
    """

    wall: Callable[[], float]
    awake: Callable[[], float]


@dataclass(frozen=True)
class Ended:
    """How a command ended: `passed`, `failed` or `stopped at its limit`."""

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
            # A group of its own, so a stop reaches what the command started.
            process_group=0,
        )
        try:
            outcome = "passed" if running.wait(limit_seconds) == 0 else "failed"
        except subprocess.TimeoutExpired:
            outcome = "stopped at its limit"
        finally:
            # Also when the queue itself is stopped: a build left running
            # would write into the copy the next check gets.
            _stop_group(running)
    seconds = clocks.awake() - awake
    slept = clocks.wall() - wall - seconds
    return Ended(outcome, round(seconds), round(slept) if slept > SLEPT_AT_LEAST else 0)


def _stop_group(running: subprocess.Popen[bytes]) -> None:
    # Nothing of the group may be left. macOS answers with the second error
    # when what is left has ended and was not yet collected.
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(running.pid, signal.SIGKILL)
    running.wait()

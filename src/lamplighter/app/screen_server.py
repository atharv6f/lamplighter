"""Starts a screen server as a child, waits for its first score, and stops it."""

import asyncio
import contextlib
import os
import signal
import subprocess
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters.mlx_screen import runs_from
from lamplighter.ports import Clock, Failure

_SOURCE = "screen server"
# The first answer comes only once the model has loaded.
FIRST_SCORE_SECONDS = 180.0
STOP_SECONDS = 10.0
# How long one look at a port, and one try at a first score, may take.
_LOOK_SECONDS = 1.0
_TRY_SECONDS = 5.0
_PAUSE_SECONDS = 0.5


@dataclass(frozen=True, slots=True)
class ServerLine:
    """One screen server: its port, base, adapter or None, and concurrency."""

    port: int
    weights_sha256: str
    adapter_sha256: str | None
    concurrency: int


# Gives the process id and command line of the program on a port, or None,
# within the seconds given.
type Listener = Callable[[int, float], tuple[int, str] | None]
# Tries to score one made-up window on the server being started, within the
# seconds given, and gives None when a score came back.
type FirstScore = Callable[[float], Awaitable[Failure | None]]


@dataclass(frozen=True, slots=True)
class ServerParts:
    """What starting a screen server takes.

    `script` is the start script, `server_dir` the folder of the server's
    program, with `~` written out, and `log` the file the server's output is
    added to.
    """

    script: Path
    server_dir: str
    log: Path
    listener: Listener
    first_score: FirstScore
    clock: Clock


async def start_server(
    line: ServerLine, parts: ServerParts
) -> subprocess.Popen[bytes] | Failure:
    """Start the line's server, and give it once it has scored a first window.

    A screen server left on the port by an earlier kill is stopped first. A
    program from anywhere else is left alone, and the start is refused with
    its program named. A server that stops, or gives no score within 180
    seconds, is stopped and the start refused.
    """
    freed = await _free_port(line.port, parts)
    if freed is not None:
        return freed
    adapter = line.adapter_sha256 or "none"
    words = [str(line.port), line.weights_sha256, adapter, str(line.concurrency)]
    parts.log.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with parts.log.open("ab") as log:
        # Its own process group, so a stop reaches whatever the script started.
        child = subprocess.Popen(
            ["/bin/sh", str(parts.script), *words],
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    try:
        scored = await _first_score(child, parts)
    except BaseException:
        # A cancel, or a stop of the command, leaves no server behind.
        stop_server(child, STOP_SECONDS)
        raise
    if scored is not None:
        stop_server(child, STOP_SECONDS)
        return scored
    return child


def stop_server(child: subprocess.Popen[bytes], seconds: float) -> None:
    """Stop the server's process group: SIGTERM, then SIGKILL after `seconds`."""
    _signal_group(child.pid, signal.SIGTERM)
    try:
        child.wait(seconds)
    except subprocess.TimeoutExpired:
        _signal_group(child.pid, signal.SIGKILL)
        child.wait()


async def _free_port(port: int, parts: ServerParts) -> Failure | None:
    found = await asyncio.to_thread(parts.listener, port, _LOOK_SECONDS)
    if found is None:
        return None
    pid, command_line = found
    program = command_line.split()[0]
    if not runs_from(program, parts.server_dir):
        return _refused(f"Port {port} is held by {program}, which is no screen server.")
    # Left by a kill of a command that held the port's lock: the screen's
    # lock for the training port, or a bench port's own. The caller holds
    # that lock now, so the server serves no one.
    for sent in (signal.SIGTERM, signal.SIGKILL):
        _signal(pid, sent)
        if await _port_freed(port, parts, STOP_SECONDS):
            return None
    return _refused(f"The screen server on port {port} did not stop.")


async def _port_freed(port: int, parts: ServerParts, seconds: float) -> bool:
    deadline = parts.clock.monotonic() + seconds
    while parts.clock.monotonic() < deadline:
        if await asyncio.to_thread(parts.listener, port, _LOOK_SECONDS) is None:
            return True
        await parts.clock.sleep(_PAUSE_SECONDS)
    return False


async def _first_score(
    child: subprocess.Popen[bytes], parts: ServerParts
) -> Failure | None:
    deadline = parts.clock.monotonic() + FIRST_SCORE_SECONDS
    while (left := deadline - parts.clock.monotonic()) > 0:
        code = child.poll()
        if code is not None:
            return _refused(
                f"The screen server stopped with code {code}. Its output is in"
                f" {parts.log}."
            )
        if await parts.first_score(min(_TRY_SECONDS, left)) is None:
            return None
        await parts.clock.sleep(_PAUSE_SECONDS)
    return _refused(
        f"The screen server gave no score within {FIRST_SCORE_SECONDS:.0f} seconds."
        f" Its output is in {parts.log}."
    )


def _signal_group(pid: int, sent: signal.Signals) -> None:
    # The group may be gone already, when the server stopped on its own.
    with contextlib.suppress(ProcessLookupError):
        os.killpg(pid, sent)


def _signal(pid: int, sent: signal.Signals) -> None:
    with contextlib.suppress(ProcessLookupError):
        os.kill(pid, sent)


def _refused(message: str) -> Failure:
    return Failure(kind="unavailable", effect="none", message=message, source=_SOURCE)

"""Running one of the harness's own programs outside a wall: git, uv or cp.

Each runs in a session of its own, so a stop reaches what it started too.
A program past its time, or whose call is cancelled, is asked to end and
given a grace to clean up before it is killed, and the call returns only
once it is gone.
"""

import asyncio
import contextlib
import os
import signal
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from lamplighter.ports import Failure

# How long a stopped program has to remove its lock files before it is killed.
GRACE_SECONDS = 2


@dataclass(frozen=True, slots=True)
class ProcessEnd:
    """How one run of a program ended: its exit code and what it wrote."""

    code: int
    out: bytes
    err: bytes

    def error_line(self) -> str:
        """Give the first line the program wrote to its error stream, or its code."""
        lines = self.err.decode("utf-8", "replace").strip().splitlines()
        return lines[0] if lines else f"it exited with {self.code}"


async def run_own(
    argv: Sequence[str],
    env: Mapping[str, str],
    seconds: float,
    what: str,
    *,
    source: str,
    stdin: bytes | None = None,
    cwd: str | None = None,
    pass_fds: Sequence[int] = (),
    most_out: int | None = None,
) -> ProcessEnd | Failure:
    """Run `argv` to its end, and give how it ended.

    The program inherits the descriptors in `pass_fds`, and no other but
    its three streams. A program that cannot start, or runs past
    `seconds`, is `unavailable`, with `what` naming it and `source` the
    adapter that ran it. So is one that writes more than `most_out` bytes to
    either stream, which keeps a program that opens files from outside from
    filling this one's memory. A run past its time or cancelled is stopped
    before the call returns or the cancel goes on, even when a second cancel
    comes while it is stopped.
    """
    try:
        process = await asyncio.create_subprocess_exec(
            *argv,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=dict(env),
            cwd=cwd,
            start_new_session=True,
            pass_fds=tuple(pass_fds),
        )
    except OSError as error:
        return _unavailable(f"{what} could not be started: {error.strerror}.", source)
    if most_out is None:
        talk = process.communicate(stdin)
    else:
        talk = _bounded_talk(process, stdin, most_out)
    try:
        out, err = await asyncio.wait_for(talk, seconds)
    except TimeoutError:
        await _stop_through_cancels(process)
        return _unavailable(f"{what} ran past {seconds} seconds.", source)
    except asyncio.CancelledError:
        await _stop_through_cancels(process)
        raise
    assert process.returncode is not None
    if most_out is not None and max(len(out), len(err)) > most_out:
        return _unavailable(f"{what} wrote more than {most_out} bytes.", source)
    return ProcessEnd(process.returncode, out, err)


async def _bounded_talk(
    process: asyncio.subprocess.Process, stdin: bytes | None, most: int
) -> tuple[bytes, bytes]:
    """Do what `communicate` does, but kill a program that writes too much.

    A stream that is too long comes back one byte longer than `most`.
    """
    assert process.stdout is not None and process.stderr is not None
    _, out, err = await asyncio.gather(
        _feed(process, stdin or b""),
        _read_up_to(process, process.stdout, most),
        _read_up_to(process, process.stderr, most),
    )
    await process.wait()
    return out, err


async def _feed(process: asyncio.subprocess.Process, data: bytes) -> None:
    assert process.stdin is not None
    # A program may end without reading its input, and its exit code says why.
    with contextlib.suppress(BrokenPipeError, ConnectionResetError):
        process.stdin.write(data)
        await process.stdin.drain()
    process.stdin.close()


async def _read_up_to(
    process: asyncio.subprocess.Process, stream: asyncio.StreamReader, most: int
) -> bytes:
    held = bytearray()
    while piece := await stream.read(64 * 1024):
        held += piece
        if len(held) > most:
            # Killed at once: it holds no lock file, and its other stream ends
            # with it, so nothing is left waiting.
            _signal(process.pid, signal.SIGKILL)
            break
    return bytes(held[: most + 1])


async def _stop_through_cancels(process: asyncio.subprocess.Process) -> None:
    """Stop the program, and only then let a cancel that came meanwhile go on.

    The stop takes at most the grace and a kill, so holding a cancel that
    long is safe, and it never leaves a program holding a lock file.
    """
    stopping = asyncio.ensure_future(_stop(process))
    cancelled = False
    while not stopping.done():
        try:
            await asyncio.shield(stopping)
        except asyncio.CancelledError:
            cancelled = True
    if cancelled:
        raise asyncio.CancelledError


async def _stop(process: asyncio.subprocess.Process) -> None:
    """Stop the program and what it started, giving it time to remove its locks.

    A git killed at once leaves `index.lock` or a ref's lock behind, and
    every later call on that repository fails until one is removed.
    """
    _signal(process.pid, signal.SIGTERM)
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(process.wait(), GRACE_SECONDS)
    # Whatever is left of the group, the program or a child it started.
    _signal(process.pid, signal.SIGKILL)
    await process.wait()


def _signal(pid: int, number: signal.Signals) -> None:
    # Its own session, so the signal reaches what the program started too. A Mac
    # gives a permission error, not "no such process", for a group whose
    # only members have ended and wait to be reaped.
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pid, number)


def _unavailable(message: str, source: str) -> Failure:
    return Failure(kind="unavailable", effect="none", message=message, source=source)

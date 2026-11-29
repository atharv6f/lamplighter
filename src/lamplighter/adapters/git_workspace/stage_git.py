"""One call of git outside a wall: its environment, its options and its result.

No other file starts git outside a wall. Every call reads no config but
the repository's own, runs no hook, no fsmonitor and no attribute file,
and reaches only paths on this Mac.
"""

import asyncio
import contextlib
import os
import signal
from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.ports import Failure

# Git's empty tree. With `attr.tree` set to it, no attribute file in any
# tree, the work tree or the index is read.
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"

# The options of every call, in this order. Each closes a door: a hook, a
# file monitor, your attribute file, the tree's attribute files, and every
# protocol but `file`.
OPTIONS = (
    "-c",
    "core.hooksPath=/dev/null",
    "-c",
    "core.fsmonitor=false",
    "-c",
    "core.attributesFile=/dev/null",
    "-c",
    f"attr.tree={EMPTY_TREE}",
    "-c",
    "protocol.allow=never",
    "-c",
    "protocol.file.allow=always",
)
# A call past this is stopped, and the method gives `unavailable`.
SECONDS = 300
# How long a stopped git has to remove its lock files before it is killed.
GRACE_SECONDS = 2
_SOURCE = "GitWorkspace"


@dataclass(frozen=True, slots=True)
class GitResult:
    """How one call of git ended: its exit code and what it wrote."""

    code: int
    out: bytes
    err: bytes

    def error_line(self) -> str:
        """Give the first line git wrote to its error stream, or its exit code."""
        lines = self.err.decode("utf-8", "replace").strip().splitlines()
        return lines[0] if lines else f"git exited with {self.code}"


class StageGit:
    """Runs git with a fixed environment and fixed options. Not a port."""

    def __init__(self, git: str, home: str, path: str) -> None:
        """Run the git at `git`, with `home` as HOME and `path` as PATH."""
        self._git = git
        self._env = {
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_ATTR_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0",
            "HOME": home,
            "LC_ALL": "C",
            "PATH": path,
        }

    def environment(self) -> dict[str, str]:
        """Give the environment every call runs with."""
        return dict(self._env)

    async def run(
        self, git_dir: str, args: Sequence[str], stdin: bytes | None = None
    ) -> GitResult | Failure:
        """Run `git --git-dir=<git_dir>` with the options and `args`.

        A `-c` among `args` is refused, so no caller can open a door the
        options closed. A call that cannot start, or runs past its time,
        is `unavailable`. A call past its time or cancelled is stopped
        before the method returns or the cancel goes on, even when a
        second cancel comes while it is stopped.
        """
        if "-c" in args:
            raise ValueError("a call of the stage's git may set no option of its own")
        argv = [self._git, f"--git-dir={git_dir}", *OPTIONS, *args]
        try:
            process = await asyncio.create_subprocess_exec(
                *argv,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=self._env,
                start_new_session=True,
            )
        except OSError as error:
            return _unavailable(f"git could not be started: {error.strerror}.")
        try:
            out, err = await asyncio.wait_for(process.communicate(stdin), SECONDS)
        except TimeoutError:
            await _stop_through_cancels(process)
            return _unavailable(f"git {args[0]} ran past {SECONDS} seconds.")
        except asyncio.CancelledError:
            await _stop_through_cancels(process)
            raise
        assert process.returncode is not None
        return GitResult(process.returncode, out, err)


async def _stop_through_cancels(process: asyncio.subprocess.Process) -> None:
    """Stop git, and only then let a cancel that came meanwhile go on.

    The stop takes at most the grace and a kill, so holding a cancel that
    long is safe, and it never leaves git holding a lock file.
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
    """Stop git and what it started, giving it time to remove its lock files.

    A git killed at once leaves `index.lock` or a ref's lock behind, and
    every later call on that repository fails until one is removed.
    """
    _signal(process.pid, signal.SIGTERM)
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(process.wait(), GRACE_SECONDS)
    # Whatever is left of the group, git itself or a child it started.
    _signal(process.pid, signal.SIGKILL)
    await process.wait()


def _signal(pid: int, number: signal.Signals) -> None:
    # Its own session, so the signal reaches what git started too. A Mac
    # gives a permission error, not "no such process", for a group whose
    # only members have ended and wait to be reaped.
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pid, number)


def _unavailable(message: str) -> Failure:
    return Failure(kind="unavailable", effect="none", message=message, source=_SOURCE)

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
# A call past this is killed, and the method gives `unavailable`.
SECONDS = 300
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
        is `unavailable`.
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
            _kill(process.pid)
            await process.wait()
            return _unavailable(f"git {args[0]} ran past {SECONDS} seconds.")
        finally:
            if process.returncode is None:
                _kill(process.pid)
        assert process.returncode is not None
        return GitResult(process.returncode, out, err)


def _kill(pid: int) -> None:
    # Its own session, so the kill reaches what git started too.
    with contextlib.suppress(ProcessLookupError):
        os.killpg(pid, signal.SIGKILL)


def _unavailable(message: str) -> Failure:
    return Failure(kind="unavailable", effect="none", message=message, source=_SOURCE)

"""Runs `docker` with a fixed environment: a short command, or one that stays."""

import asyncio
import contextlib
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass

from lamplighter.ports import Clock

# Where Docker Desktop puts `docker` and its credential helper, and the
# system's own programs. Nothing of the harness's own environment reaches a
# Docker command, so no key can leak into one by accident.
_PATH = "/usr/local/bin:/usr/bin:/bin"


@dataclass(frozen=True, slots=True)
class DockerResult:
    """How one Docker command ended.

    `exit_code` is None when the command did not run to its end: `docker`
    could not be started, or the command ran out of time and was killed.
    `error` then says which.
    """

    exit_code: int | None
    output: str
    error: str

    @property
    def ok(self) -> bool:
        """Say whether the command ran to its end and exited with 0."""
        return self.exit_code == 0


class DockerRunner:
    """Runs `docker` by its path, with no shell, and gives a value, not an exception.

    A command that runs past `limit_seconds` is killed. A cancel kills it
    too, and then goes on up.
    """

    def __init__(
        self, docker: str, home: str, clock: Clock, limit_seconds: float
    ) -> None:
        """Run the `docker` at this path, with this `HOME`."""
        self._docker = docker
        self._env = {"HOME": home, "PATH": _PATH, "LC_ALL": "C"}
        self._clock = clock
        self._limit_seconds = limit_seconds

    @property
    def docker(self) -> str:
        """The path of the `docker` program this runner runs."""
        return self._docker

    @property
    def env(self) -> dict[str, str]:
        """The whole environment a Docker command is given."""
        return dict(self._env)

    async def run(self, args: Sequence[str]) -> DockerResult:
        """Run `docker` with these words, and give how it ended."""
        try:
            process = await asyncio.create_subprocess_exec(
                self._docker,
                *args,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=self._env,
            )
        except OSError as error:
            return DockerResult(
                None, "", f"docker could not be started: {error.strerror}"
            )
        talk = asyncio.ensure_future(process.communicate())
        timer = asyncio.ensure_future(self._clock.sleep(self._limit_seconds))
        try:
            await asyncio.wait({talk, timer}, return_when=asyncio.FIRST_COMPLETED)
        except asyncio.CancelledError:
            _stop(process, talk, timer)
            raise
        if not talk.done():
            _stop(process, talk, timer)
            await process.wait()
            return DockerResult(
                None, "", f"docker ran out of its {self._limit_seconds:g} seconds"
            )
        timer.cancel()
        output, error = talk.result()
        return DockerResult(
            process.returncode,
            output.decode(errors="replace"),
            error.decode(errors="replace"),
        )

    async def start(self, args: Sequence[str]) -> asyncio.subprocess.Process | None:
        """Start `docker` with these words, to run until its input ends.

        It gets pipes to its standard input and output, and no time limit:
        its owner reads its output and ends it. None when `docker` could not
        be started.
        """
        try:
            return await asyncio.create_subprocess_exec(
                self._docker,
                *args,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=self._env,
            )
        except OSError:
            return None


def _stop(
    process: asyncio.subprocess.Process,
    talk: asyncio.Future[tuple[bytes, bytes]],
    timer: asyncio.Future[None],
) -> None:
    # A process that has already ended is fine. The event loop reaps a
    # killed one even when nothing waits for it.
    with contextlib.suppress(ProcessLookupError):
        process.kill()
    talk.cancel()
    timer.cancel()

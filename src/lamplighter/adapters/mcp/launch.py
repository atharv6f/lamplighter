"""Starts a local connector server: its program checked, its folder, its variables."""

import asyncio
import hashlib
import os
import stat
from collections.abc import Callable, Sequence
from pathlib import Path

from lamplighter.adapters.mcp.call_answer import SOURCE
from lamplighter.adapters.mcp_stdio import StdioTransport
from lamplighter.adapters.mcp_wire import SessionFailure
from lamplighter.ports import Failure, Secret, SignIn, StdioServer

# Only what a program needs to find the system's own tools. Nothing of the
# harness's own environment is passed on, so no key reaches a server.
_PATH = "/usr/bin:/bin"
_READ_BYTES = 1024 * 1024

# The words that go before the command, given the program file and the
# server's folder: the wall's `sandbox-exec` part, or nothing for the
# bench's made-up servers.
type WallPrefix = Callable[[str, str], Sequence[str]]


class Launcher:
    """Starts one stdio server's program, and only the program you reviewed.

    Before each start the program file is hashed and compared with the
    hash in your file, so a program replaced while nothing ran is never
    started. The server's folder is its `HOME` and `TMPDIR`, and the only
    folder its wall lets it write.
    """

    def __init__(
        self,
        server: str,
        record: StdioServer,
        sign_in: SignIn,
        connectors_folder: str,
        wall: WallPrefix,
    ) -> None:
        """Start the program of `record`, keeping its files under `connectors_folder`.

        A review starts a server from its file alone, before any copy is
        approved, so the launcher takes the file's own records.
        """
        self._name = server
        self._record = record
        # The bench's made-up server runs the bench's own Python on its
        # script, so the script is the program that is checked.
        place = 1 if sign_in.kind == "none" else 0
        self._program = record.command[place]
        self._folder = Path(connectors_folder, server)
        self._wall = wall

    async def start(
        self, token: Secret | None
    ) -> StdioTransport | SessionFailure | Failure:
        """Start the program with `token` in its token variable, or say why not."""
        refused = await self._program_refused() or self._folder_refused()
        if refused is not None:
            return refused
        argv = (*self._wall(self._program, str(self._folder)), *self._record.command)
        return await StdioTransport.start(argv, self._env(token), str(self._folder))

    async def _program_refused(self) -> Failure | None:
        try:
            found = await asyncio.to_thread(_sha256_of, self._program)
        except OSError as error:
            return Failure(
                "unavailable",
                "none",
                f"The {self._name} program could not be read, so it was not"
                f" started: {error.strerror or type(error).__name__}.",
                SOURCE,
            )
        if found is None:
            return Failure(
                "unavailable",
                "none",
                f"The {self._name} program is not a regular file, so it was not"
                " started.",
                SOURCE,
            )
        if found != self._record.command_sha256:
            return Failure(
                "denied",
                "none",
                f"The {self._name} program is not the one you reviewed: its hash"
                " changed.",
                SOURCE,
            )
        return None

    def _folder_refused(self) -> Failure | None:
        try:
            self._folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            # A folder made before, or by hand, may be open to others.
            self._folder.chmod(0o700)
        except OSError as error:
            return Failure(
                "unavailable",
                "none",
                f"The {self._name} server's folder could not be made, so it was"
                f" not started: {error.strerror or type(error).__name__}.",
                SOURCE,
            )
        return None

    def _env(self, token: Secret | None) -> dict[str, str]:
        env = dict(self._record.env)
        if token is not None and self._record.token_env is not None:
            env[self._record.token_env] = token.reveal()
        # Set last, so these four are always the harness's own.
        folder = str(self._folder)
        env.update(HOME=folder, TMPDIR=folder, PATH=_PATH, LC_ALL="C")
        return env


def _sha256_of(path: str) -> str | None:
    # Opened without waiting, and read only when it is a regular file: a
    # pipe or a device at the path would hold a worker thread for ever.
    descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    with open(descriptor, "rb") as program:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            return None
        digest = hashlib.sha256()
        while chunk := program.read(_READ_BYTES):
            digest.update(chunk)
    return digest.hexdigest()

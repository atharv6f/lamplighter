"""Runs llama.cpp on a model file while the model is in use, one model at a time.

The server is started by the first call that needs it and stays up for
the next. A call for another file waits until the calls it has are over,
then takes its place, since two models rarely fit in memory together. It
listens on a socket in a folder that only you can open. It runs in this
process's own group, not a group of its own: launchd ends every process
of the service's group when the service ends, so a kill of the service
ends the server too.
"""

import asyncio
import contextlib
import dataclasses
import subprocess
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

import httpx

from lamplighter.adapters.model_files import read_header
from lamplighter.app.tried_server import stop_tried
from lamplighter.ports import Clock, Failure, FailureKind

_SOURCE = "model file"
_SOCKET = "model.sock"
_PAUSE_SECONDS = 0.25
_ANSWER_SECONDS = 5.0
_OK = 200
# After this long with no call the server lets go of the model's memory, and
# the next call loads it again.
_IDLE_SECONDS = 30 * 60
# The prompts of past calls are kept in memory up to this many MiB. With one
# call at a time, a small one between two turns of a chat would otherwise
# make the whole chat be read again.
_PROMPTS_MIB = 2048
# The most tokens a reply may think for, and the note that then ends its
# thinking. Both are what this repo's own local model was measured with.
_THINKING = 8192
_THOUGHT_LONG = (
    "Considering the limited time, I have to give the solution based on the"
    " thinking directly now."
)
# What a kind of model is started with beside that, by the name llama.cpp has
# for the kind. Muse Glimmer thinks as long as it can unless told how hard to.
# Qwen4's files give the rest of their maker's sampling, but not its `min_p` of
# 0, and llama.cpp would take 0.05.
_OWN_FLAGS = {
    "muse-glimmer": ("--reasoning-effort", "low"),
    "qwen4exp": ("--min-p", "0"),
}
# The end of what the server wrote, where it says why it could not start.
_LAST_WORDS = 2000


@dataclass(frozen=True, slots=True)
class ServedFile:
    """A model file to run, the name requests call it by, and its window.

    `projector` is the file it sees images with, or None when it sees none.
    """

    path: Path
    name: str
    window: int
    projector: Path | None = None


@dataclass(frozen=True, slots=True)
class FileServerParts:
    """What the servers are started with.

    `program` finds llama.cpp's `llama-server`, and may download it first, or
    gives why there is none. `folder` makes a new folder only you can open, for the
    socket. `log` is the file the server's own output goes to, written anew
    at each start.
    """

    program: Callable[[], Awaitable[Path | Failure]]
    folder: Callable[[], Path]
    log: Path
    home: Path
    clock: Clock


@dataclass(slots=True)
class _Running:
    file: ServedFile
    child: subprocess.Popen[bytes]
    socket: Path
    # False until it has answered once, which is when the model is loaded.
    is_up: bool = False


class FileServer:
    """The one server of this process that runs model files.

    It stays up once a call has started it, and lets go of the model's
    memory by itself when no call comes. `end` stops it, and belongs at the
    end of the process.
    """

    def __init__(self, parts: FileServerParts) -> None:
        """Take what a server is started with. Nothing is started yet."""
        self._parts = parts
        self._calls = 0
        self._running: _Running | None = None
        # Held while a call finds or starts its server, so two calls never
        # start two, and calls take their turn in the order they came.
        self._turn = asyncio.Lock()
        self._idle = asyncio.Event()
        self._idle.set()

    def end(self) -> None:
        """Stop the server, if one is up, without waiting for its calls."""
        running, self._running = self._running, None
        if running is not None:
            running.child.kill()
            running.child.wait()
            _remove_folder(running.socket)

    def ready(self, file: ServedFile) -> Failure | None:
        """Say why the file could not be run now, or None. It starts nothing."""
        if not file.path.is_file():
            return _failed("fatal", f"The model's file {file.path} is not there.")
        return None

    @contextlib.asynccontextmanager
    async def serving(
        self, file: ServedFile, seconds: float
    ) -> AsyncGenerator[Path | Failure]:
        """Keep a server of the file up while entered, and give its socket.

        It gives a failure when none answers within the seconds. A server that is
        still loading when its call is cancelled goes on loading: the next call for
        the file waits for what is left, and one for another file stops it.
        """
        try:
            async with asyncio.timeout(seconds) as limit, self._turn:
                socket = await self._in_time(file, limit)
        except TimeoutError:
            socket = _failed("timeout", "The model did not start in time.")
        if isinstance(socket, Failure):
            yield socket
            return
        self._calls += 1
        self._idle.clear()
        try:
            yield socket
        finally:
            self._calls -= 1
            if self._calls == 0:
                self._idle.set()

    async def _in_time(
        self, file: ServedFile, limit: asyncio.Timeout
    ) -> Path | Failure:
        """Give the server's socket, and stop one that isn't up within the limit."""
        try:
            return await self._socket_of(file)
        except asyncio.CancelledError:
            running = self._running
            if limit.expired() and running is not None and not running.is_up:
                await self._stopped()
            raise

    async def _socket_of(self, file: ServedFile) -> Path | Failure:
        running = self._running
        if (
            running is not None
            and running.file == file
            and running.child.poll() is None
        ):
            return await self._once_up(running)
        await self._idle.wait()
        await self._stopped()
        why = self.ready(file)
        if why is not None:
            return why
        program = await self._parts.program()
        if isinstance(program, Failure):
            return program
        return await self._started(program, file)

    async def _stopped(self) -> None:
        running, self._running = self._running, None
        if running is not None:
            await stop_tried(running.child, self._parts.clock)
            _remove_folder(running.socket)

    async def _started(self, program: Path, file: ServedFile) -> Path | Failure:
        socket = self._parts.folder() / _SOCKET
        self._running = _Running(file, self._child(program, file, socket), socket)
        return await self._once_up(self._running)

    async def _once_up(self, running: _Running) -> Path | Failure:
        """Give the server's socket once it answers, or why it stopped."""
        failed = None if running.is_up else await self._answered(running)
        # One that ended by itself is cleared away by the next call.
        if failed is not None:
            return failed
        running.is_up = True
        return running.socket

    def _child(
        self, program: Path, file: ServedFile, socket: Path
    ) -> subprocess.Popen[bytes]:
        self._parts.log.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self._parts.log.open("wb") as log:
            return subprocess.Popen(
                [
                    str(program),
                    *("--host", str(socket)),
                    *("--model", str(file.path)),
                    *("--alias", file.name),
                    *("--ctx-size", str(file.window)),
                    *("--parallel", "1"),
                    *("--cache-ram", str(_PROMPTS_MIB)),
                    *("--sleep-idle-seconds", str(_IDLE_SECONDS)),
                    *("--reasoning-budget", str(_THINKING)),
                    *("--reasoning-budget-message", _THOUGHT_LONG),
                    *_projected(file),
                    *_own_flags(file),
                    "--jinja",
                    "--no-webui",
                    # It never downloads anything by itself.
                    "--offline",
                ],
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                # None of your shell's variables, some of which it reads as
                # settings, and some of which may be secrets.
                env={"HOME": str(self._parts.home), "PATH": "/usr/bin:/bin"},
            )

    async def _answered(self, running: _Running) -> Failure | None:
        """Wait until the server is ready, or give why it stopped."""
        transport = httpx.AsyncHTTPTransport(uds=str(running.socket))
        async with httpx.AsyncClient(
            transport=transport, trust_env=False, timeout=_ANSWER_SECONDS
        ) as http:
            while running.child.poll() is None:
                # Nothing listens yet, or it is still loading the model.
                with contextlib.suppress(httpx.RequestError):
                    answer = await http.get("http://127.0.0.1:1/health")
                    if answer.status_code == _OK:
                        return None
                await self._parts.clock.sleep(_PAUSE_SECONDS)
        said = self._parts.log.read_bytes()[-_LAST_WORDS:].decode("utf-8", "replace")
        why = _failed("fatal", f"llama.cpp could not run {running.file.path.name}.")
        return dataclasses.replace(why, detail={"output": said})


def _projected(file: ServedFile) -> tuple[str, ...]:
    return () if file.projector is None else ("--mmproj", str(file.projector))


def _own_flags(file: ServedFile) -> tuple[str, ...]:
    header = read_header(file.path)
    return () if header is None else _OWN_FLAGS.get(header.kind or "", ())


def _remove_folder(socket: Path) -> None:
    # The server leaves its socket behind when it ends.
    socket.unlink(missing_ok=True)
    socket.parent.rmdir()


def _failed(kind: FailureKind, message: str) -> Failure:
    return Failure(kind=kind, effect="none", message=message, source=_SOURCE)

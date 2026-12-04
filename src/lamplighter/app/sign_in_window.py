"""Opens a window for you to sign in to a site, and reads what Playwright saves.

Playwright's `open --save-storage <path>` writes the window's cookies and
storage to the path when you close it. Here the path is a named pipe in a
new folder of your own, so the state goes from Playwright's memory to
this process's without being written to a file. The folder is removed
whatever happens.
"""

import os
import shutil
import signal
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path

from lamplighter.ports import Failure

# How long Playwright is given to close its browser once it is asked to,
# and how long the read may go on once Playwright has ended.
_CLOSE_SECONDS = 10.0
_READ_CHUNK = 65_536
SOURCE = "browser_cmd"


@dataclass(frozen=True, slots=True)
class Window:
    """Where the sign-in window's programs are, and how long it may stay open.

    `node` is the `[browser] node` setting, `cli` Playwright's command in
    the checkout's `browser/sign_in`, and `home` the `HOME` it is given,
    where Playwright keeps its Chromium.
    """

    node: str
    cli: Path
    home: str
    limit_seconds: float


def missing_program(window: Window) -> Failure | None:
    """Say which of the window's programs is not there, before any window opens."""
    if not (os.path.isfile(window.node) and os.access(window.node, os.X_OK)):
        return _failed(
            f"Node is not at {window.node}. Install it, for example with brew"
            " install node, or set [browser] node."
        )
    if not window.cli.is_file():
        folder = window.cli.parents[2]
        return _failed(
            f"The Playwright for signing in is not installed. Run npm ci in"
            f" {folder}, then npx playwright install chromium there."
        )
    return None


def saved_state(window: Window, origin: str, most_bytes: int) -> bytes | Failure:
    """Open a window on `origin`, and give what Playwright saved once you closed it.

    It gives the bytes as Playwright wrote them, at most `most_bytes`. A
    window that ended with nothing written gives empty bytes, which the
    sign-in's save then refuses with its own reason. A window left open
    past its time, or a Ctrl-C, asks Playwright to close its browser, and
    keeps nothing it wrote.
    """
    # Made by the system with mode 0700, so no other user can open the pipe.
    folder = Path(tempfile.mkdtemp(prefix="lamplighter-sign-in-"))
    try:
        pipe = folder / "state"
        os.mkfifo(pipe, 0o600)
        with _OpenPipe(pipe) as opened:
            reader = _PipeReader(opened.read_end, most_bytes)
            reader.start()
            ended = _run_window(window, pipe, origin)
            # Playwright has ended, so the last writer left is this
            # process's own: closing it ends the read at what was written.
            opened.close_write_end()
            reader.join(_CLOSE_SECONDS)
        return _state_of(ended, reader, most_bytes)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _run_window(window: Window, pipe: Path, origin: str) -> int | Failure:
    opened = ["open", "--browser", "chromium", "--save-storage", str(pipe), origin]
    try:
        node = subprocess.Popen(
            [window.node, str(window.cli), *opened],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            # Playwright's own errors, such as a Chromium not installed,
            # reach your terminal. It never prints the state.
            env={"HOME": window.home, "PATH": "/usr/bin:/bin", "LC_ALL": "C"},
        )
    except OSError as error:
        return _failed(f"Node could not be started: {error.strerror}.")
    try:
        return node.wait(window.limit_seconds)
    except subprocess.TimeoutExpired:
        _close(node)
        return _failed(
            "Nothing was saved: the window was open longer than a sign-in may"
            " take, so it was closed. Sign in again."
        )
    except KeyboardInterrupt:
        _close(node)
        return _failed("Nothing was saved: the sign-in was cancelled.")


def _close(node: subprocess.Popen[bytes]) -> None:
    # Playwright closes its browser on SIGINT. A kill would leave the
    # browser, which Playwright starts in a group of its own, and its
    # profile folder, so it is only for a Playwright that does not end.
    node.send_signal(signal.SIGINT)
    try:
        node.wait(_CLOSE_SECONDS)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        node.kill()
        node.wait()


def _state_of(
    ended: int | Failure, reader: "_PipeReader", most_bytes: int
) -> bytes | Failure:
    if isinstance(ended, Failure):
        return ended
    if ended != 0:
        return _failed(
            f"Nothing was saved: Playwright ended with exit {ended}. Its message,"
            " if it gave one, is above."
        )
    if reader.is_alive() or reader.read is None:
        return _failed("Nothing was saved: Playwright did not finish writing.")
    if len(reader.read) > most_bytes:
        return _failed(
            f"Nothing was saved: Playwright wrote more than {most_bytes:,} bytes."
        )
    return reader.read


class _OpenPipe:
    """Both ends of the pipe, opened by this process before Playwright starts.

    With this process holding a write end, a read never waits for a writer
    to open the pipe, and ends only once this end is closed too, so
    Playwright's open, its write and its end can come in any order.
    """

    def __init__(self, pipe: Path) -> None:
        # A read end opened without waiting, then a write end, which opens
        # at once since a reader is there. The read end then waits for data.
        self.read_end = os.open(pipe, os.O_RDONLY | os.O_NONBLOCK)
        self._write_end: int | None = os.open(pipe, os.O_WRONLY | os.O_NONBLOCK)
        os.set_blocking(self.read_end, True)

    def __enter__(self) -> "_OpenPipe":
        return self

    def __exit__(self, *raised: object) -> None:
        self.close_write_end()

    def close_write_end(self) -> None:
        """Close this process's write end, once, so the read can end."""
        if self._write_end is not None:
            os.close(self._write_end)
            self._write_end = None


class _PipeReader(threading.Thread):
    """Reads the pipe until its writers close it, or it holds more than the limit.

    It closes the read end when it stops, so a writer of more than the
    limit gets an error, not a wait. It is a daemon, so a read that never
    ends cannot keep the command from ending.
    """

    def __init__(self, read_end: int, most_bytes: int) -> None:
        super().__init__(daemon=True)
        self._read_end = read_end
        self._most_bytes = most_bytes
        self.read: bytes | None = None

    def run(self) -> None:
        chunks: list[bytes] = []
        size = 0
        try:
            while size <= self._most_bytes:
                chunk = os.read(self._read_end, _READ_CHUNK)
                if not chunk:
                    break
                chunks.append(chunk)
                size += len(chunk)
        finally:
            os.close(self._read_end)
        self.read = b"".join(chunks)


def _failed(message: str) -> Failure:
    return Failure(kind="needs_user", effect="none", message=message, source=SOURCE)

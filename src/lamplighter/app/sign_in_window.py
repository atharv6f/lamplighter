"""Opens a window for you to sign in to a site, and reads what Playwright saves.

Playwright's `open --save-storage <path>` writes the window's cookies and
storage to the path when you close it. Here the path is a named pipe in a
new folder of your own, so the state goes from Playwright's memory to
this process's without being written to a file. The folder is removed
whatever happens.
"""

import os
import shutil
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path

from lamplighter.ports import Failure

# How long the read may go on once the window's program has ended.
_DRAIN_SECONDS = 10.0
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


def saved_state(window: Window, origin: str, most_bytes: int) -> bytes | Failure:
    """Open a window on `origin`, and give what Playwright saved once you closed it.

    It gives the bytes as Playwright wrote them, at most `most_bytes`. A
    window that ended with nothing written gives empty bytes, which the
    sign-in's save then refuses with its own reason.
    """
    missing = _missing_program(window)
    if missing is not None:
        return missing
    # Made by the system with mode 0700, so no other user can open the pipe.
    folder = Path(tempfile.mkdtemp(prefix="lamplighter-sign-in-"))
    try:
        pipe = folder / "state"
        os.mkfifo(pipe, 0o600)
        reader = _PipeReader(pipe, most_bytes)
        reader.start()
        ended = _run_window(window, pipe, origin)
        return _read_after(reader, pipe, ended, most_bytes)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _missing_program(window: Window) -> Failure | None:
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


def _run_window(window: Window, pipe: Path, origin: str) -> Failure | None:
    opened = ["open", "--browser", "chromium", "--save-storage", str(pipe), origin]
    try:
        subprocess.run(
            [window.node, str(window.cli), *opened],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            # Playwright's own errors, such as a Chromium not installed,
            # reach your terminal. It never prints the state.
            env={"HOME": window.home, "PATH": "/usr/bin:/bin", "LC_ALL": "C"},
            timeout=window.limit_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return _failed(
            "Nothing was saved: the window was open longer than a sign-in may"
            " take, so it was closed. Sign in again."
        )
    except OSError as error:
        return _failed(f"Node could not be started: {error.strerror}.")
    return None


def _read_after(
    reader: "_PipeReader", pipe: Path, ended: Failure | None, most_bytes: int
) -> bytes | Failure:
    # Playwright writes the state before it ends. When it never opened the
    # pipe, the read still waits in its open: opening the pipe to write and
    # closing it ends that wait with nothing read. When the read is past its
    # open, this adds no byte, and the read ends at the end of what was
    # written.
    _open_and_close(pipe)
    reader.join(_DRAIN_SECONDS)
    if ended is not None:
        return ended
    if reader.is_alive() or reader.read is None:
        return _failed("Nothing was saved: Playwright did not finish writing.")
    if len(reader.read) > most_bytes:
        return _failed(
            f"Nothing was saved: Playwright wrote more than {most_bytes:,} bytes."
        )
    return reader.read


def _open_and_close(pipe: Path) -> None:
    try:
        end = os.open(pipe, os.O_WRONLY | os.O_NONBLOCK)
    except OSError:
        # No read waits on the pipe any more: it has opened and ended.
        return
    os.close(end)


class _PipeReader(threading.Thread):
    """Reads the pipe once, until its writer closes it, at most one byte past the limit.

    It is a daemon, so a read that never ends cannot keep the command from
    ending.
    """

    def __init__(self, pipe: Path, most_bytes: int) -> None:
        super().__init__(daemon=True)
        self._pipe = pipe
        self._most_bytes = most_bytes
        self.read: bytes | None = None

    def run(self) -> None:
        # The open waits until a writer opens the pipe too.
        with self._pipe.open("rb") as pipe:
            self.read = pipe.read(self._most_bytes + 1)


def _failed(message: str) -> Failure:
    return Failure(kind="needs_user", effect="none", message=message, source=SOURCE)

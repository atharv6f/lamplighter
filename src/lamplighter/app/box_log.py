"""Copies a trial's request log into its box, where the task's check reads it.

The box is the agent's: its commands could leave a link in place of any
folder in it, to have this process write where the link leads. So each
step opens the next folder by name inside the one before, and follows no
link, and whatever the agent left at `.browser` is removed first. The
trial copies only after a sweep that ended every process of the run.
"""

import os
import shutil
import stat
from pathlib import Path

from lamplighter.bench import BoundWord
from lamplighter.ports import Failure

# Where the check finds the log, inside the work folder the task sees as
# /app.
_FOLDER = ".browser"
_FILE = "requests.jsonl"
_FOLDER_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def copy_log_into_box(log: Path, box: Path) -> BoundWord | Failure | None:
    """Write the log to `work/.browser/requests.jsonl` in `box`, through no link.

    A log that was never made, as when no reader started, is written as an
    empty file, so every trial of a task with pages leaves the same file.
    Every folder in the box is the agent's, and a mode, a link or a folder
    that cannot be cleared there makes a step fail: that is what the agent
    left, so it gives `unreadable`, as the bounds do for a folder they
    cannot read. Only a log this process cannot read is a failure.
    """
    try:
        text = log.read_bytes() if log.exists() else b""
    except OSError as error:
        return Failure(
            kind="fatal",
            effect="none",
            message=f"The reader's request log could not be read: {error}.",
            source="box_log",
        )
    try:
        _write(text, box)
    except OSError:
        return "unreadable"
    return None


def _write(text: bytes, box: Path) -> None:
    box_fd = os.open(box, _FOLDER_FLAGS)
    try:
        work_fd = os.open("work", _FOLDER_FLAGS, dir_fd=box_fd)
    finally:
        os.close(box_fd)
    try:
        _remove(_FOLDER, work_fd)
        os.mkdir(_FOLDER, 0o755, dir_fd=work_fd)
        folder_fd = os.open(_FOLDER, _FOLDER_FLAGS, dir_fd=work_fd)
    finally:
        os.close(work_fd)
    try:
        # The folder is new, and no process of the agent's runs, so nothing
        # is in it; the flags hold to no link even so.
        file_fd = os.open(
            _FILE,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o644,
            dir_fd=folder_fd,
        )
    finally:
        os.close(folder_fd)
    with os.fdopen(file_fd, "wb") as written:
        written.write(text)


def _remove(name: str, folder_fd: int) -> None:
    # A link is removed itself, never what it leads to.
    try:
        found = os.stat(name, dir_fd=folder_fd, follow_symlinks=False)
    except FileNotFoundError:
        return
    if stat.S_ISDIR(found.st_mode):
        shutil.rmtree(name, dir_fd=folder_fd)
    else:
        os.unlink(name, dir_fd=folder_fd)

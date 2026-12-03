"""Copies a trial's request log into its box, where the task's check reads it.

The box is the agent's: its commands could leave a link in place of any
folder in it, to have this process write where the link leads. So each
step opens the next folder by name inside the one before, and follows no
link, and whatever the agent left at `.browser` is removed first. The
copy runs after the trial's sweep, so nothing of the agent's runs then.
"""

import os
import shutil
import stat
from pathlib import Path

from lamplighter.ports import Failure

# Where the check finds the log, inside the work folder the task sees as
# /app.
FOLDER = ".browser"
FILE = "requests.jsonl"
_FOLDER_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def copy_log_into_box(log: Path, box: Path) -> Failure | None:
    """Write the log to `work/.browser/requests.jsonl` in `box`, through no link.

    A log that was never made, as when no reader started, is written as an
    empty file, so every trial of a task with pages leaves the same file.
    """
    text = log.read_bytes() if log.exists() else b""
    try:
        _write(text, box)
    except OSError as error:
        return Failure(
            kind="fatal",
            effect="none",
            message=f"The reader's request log could not go into the box: {error}.",
            source="box_log",
        )
    return None


def _write(text: bytes, box: Path) -> None:
    box_fd = os.open(box, _FOLDER_FLAGS)
    try:
        work_fd = os.open("work", _FOLDER_FLAGS, dir_fd=box_fd)
    finally:
        os.close(box_fd)
    try:
        _remove(FOLDER, work_fd)
        os.mkdir(FOLDER, 0o755, dir_fd=work_fd)
        folder_fd = os.open(FOLDER, _FOLDER_FLAGS, dir_fd=work_fd)
    finally:
        os.close(work_fd)
    try:
        # The folder is new, so nothing of the agent's is in it.
        file_fd = os.open(FILE, os.O_WRONLY | os.O_CREAT, 0o644, dir_fd=folder_fd)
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

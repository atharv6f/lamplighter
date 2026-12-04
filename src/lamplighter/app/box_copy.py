"""Copies files of a trial's harness into its box, where the task's check reads them.

The box is the agent's: its commands could leave a link in place of any
folder in it, to have this process write where the link leads. So each
step opens the next folder by name inside the one before and follows no
link, and whatever the agent left at the folder's name is removed first.
The trial copies only after a sweep that ended every process of the run.
"""

import os
import shutil
import stat
from collections.abc import Mapping
from pathlib import Path

from lamplighter.bench import BoundWord
from lamplighter.ports import Failure

_FOLDER_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def copy_into_box(
    files: Mapping[str, Path], box: Path, folder: str
) -> BoundWord | Failure | None:
    """Write each file to `work/<folder>/<name>` in `box`, through no link.

    A folder in the box that a step cannot open or clear is what the agent
    left, so it gives `unreadable`, as the bounds do for a folder they
    cannot read. Only a file of the harness this process cannot read is a
    failure.
    """
    try:
        texts = {name: source.read_bytes() for name, source in files.items()}
    except OSError as error:
        return Failure(
            kind="fatal",
            effect="none",
            message=f"A file for the trial's box could not be read: {error}.",
            source="box_copy",
        )
    try:
        _write(texts, box, folder)
    except OSError:
        return "unreadable"
    return None


def _write(texts: Mapping[str, bytes], box: Path, folder: str) -> None:
    box_fd = os.open(box, _FOLDER_FLAGS)
    try:
        work_fd = os.open("work", _FOLDER_FLAGS, dir_fd=box_fd)
    finally:
        os.close(box_fd)
    try:
        _remove(folder, work_fd)
        os.mkdir(folder, 0o755, dir_fd=work_fd)
        folder_fd = os.open(folder, _FOLDER_FLAGS, dir_fd=work_fd)
    finally:
        os.close(work_fd)
    try:
        for name, text in texts.items():
            _write_file(name, text, folder_fd)
    finally:
        os.close(folder_fd)


def _write_file(name: str, text: bytes, folder_fd: int) -> None:
    # The folder is new and no process of the agent's runs, so nothing is
    # in it; the flags hold to no link even so.
    file_fd = os.open(
        name,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
        0o644,
        dir_fd=folder_fd,
    )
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

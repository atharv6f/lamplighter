"""Reads a file or a whole folder of the work folder, as the file tools do.

Each name is opened through the handle of the folder above it, from the
work folder down, with O_NOFOLLOW and without waiting. A run's commands
can write anything in the work folder, so a link, a pipe or any other
entry that is not a regular file or a folder refuses the whole read, and
nothing is copied from it.
"""

import itertools
import os
import stat
from dataclasses import dataclass

from lamplighter.adapters import shown
from lamplighter.adapters.builtin_tools import (
    Refused,
    WorkFolder,
    open_existing,
    open_folder,
    open_work_folder,
    path_parts,
    read_up_to,
)

# Far above what a check or its planted cases need, so a folder over it is
# a mistake, and nothing a run left can fill the memory.
MOST_TREE_BYTES = 16_777_216
MOST_TREE_ENTRIES = 4_096
# Each level holds a handle open while the walk is below it.
MOST_TREE_DEPTH = 32
_FOLDER_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
_FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC


@dataclass(frozen=True, slots=True)
class Tree:
    """A folder's contents: its folders, each before what it holds, and its files.

    Each path is below the folder that was read, with `/` between its
    parts. The files hold their bytes.
    """

    folders: tuple[str, ...]
    files: tuple[tuple[str, bytes], ...]


def read_work_file(work_dir: str, path: str, most: int) -> bytes | str:
    """Give the bytes of the regular file at `path`, or why it is not read."""
    parts = path_parts(path, work_dir)
    if isinstance(parts, Refused):
        return parts.text
    work = _work_folder(work_dir)
    if isinstance(work, str):
        return work
    try:
        opened = open_existing(work, parts, shown(path))
    finally:
        os.close(work.fd)
    if opened is None:
        return f"There is no file {shown(path)} in the work folder."
    if isinstance(opened, Refused):
        return opened.text
    data = read_up_to(opened, most)
    if len(data) > most:
        return f"{shown(path)} is over {most} bytes, so nothing was copied."
    return data


def read_work_folder(work_dir: str, path: str) -> Tree | str:
    """Give everything in the folder at `path`, or why it is not read."""
    parts = path_parts(path, work_dir)
    if isinstance(parts, Refused):
        return parts.text
    work = _work_folder(work_dir)
    if isinstance(work, str):
        return work
    try:
        opened = open_folder(work, parts, shown(path))
    finally:
        os.close(work.fd)
    if opened is None:
        return f"There is no folder {shown(path)} in the work folder."
    if isinstance(opened, Refused):
        return opened.text
    walk = _Walk(path)
    try:
        refused = walk.folder(opened, "", 1)
    finally:
        os.close(opened)
    if refused is not None:
        return refused
    return Tree(tuple(walk.folders), tuple(walk.files))


class _Walk:
    """What a walk has read so far, and how much."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.folders: list[str] = []
        self.files: list[tuple[str, bytes]] = []
        self.size = 0

    def folder(self, handle: int, below: str, depth: int) -> str | None:
        if depth > MOST_TREE_DEPTH:
            return f"{shown(self.path)} is over {MOST_TREE_DEPTH} folders deep."
        try:
            names = self._names(handle)
        except OSError as error:
            return (
                f"{shown(f'{self.path}/{below}')} could not be read: {error.strerror}."
            )
        for name in names:
            refused = self._entry(handle, name, f"{below}{name}", depth)
            if refused is not None:
                return refused
        return None

    def _names(self, handle: int) -> list[str]:
        # Read one past what may be left, so a folder of millions of names
        # is never listed whole: the bound below then refuses it.
        left = MOST_TREE_ENTRIES - len(self.folders) - len(self.files) + 1
        with os.scandir(handle) as entries:
            return sorted(entry.name for entry in itertools.islice(entries, left))

    def _entry(self, handle: int, name: str, inner: str, depth: int) -> str | None:
        if len(self.folders) + len(self.files) >= MOST_TREE_ENTRIES:
            return f"{shown(self.path)} holds over {MOST_TREE_ENTRIES} entries."
        shown_path = shown(f"{self.path}/{inner}")
        try:
            mode = os.stat(name, dir_fd=handle, follow_symlinks=False).st_mode
            if stat.S_ISDIR(mode):
                opened = os.open(name, _FOLDER_FLAGS, dir_fd=handle)
                self.folders.append(inner)
                try:
                    return self.folder(opened, f"{inner}/", depth + 1)
                finally:
                    os.close(opened)
            if not stat.S_ISREG(mode):
                return _not_copied(shown_path)
            opened = os.open(name, _FILE_FLAGS, dir_fd=handle)
        except OSError:
            # Swapped for a link or a pipe after the look, or gone.
            return _not_copied(shown_path)
        if not stat.S_ISREG(os.fstat(opened).st_mode):
            os.close(opened)
            return _not_copied(shown_path)
        data = read_up_to(opened, MOST_TREE_BYTES - self.size)
        self.size += len(data)
        if self.size > MOST_TREE_BYTES:
            return f"{shown(self.path)} is over {MOST_TREE_BYTES} bytes in all."
        self.files.append((inner, data))
        return None


def _work_folder(work_dir: str) -> WorkFolder | str:
    try:
        return open_work_folder(work_dir)
    except OSError as error:
        return f"The work folder {work_dir} could not be opened: {error.strerror}."


def _not_copied(path: str) -> str:
    return f"{path} is not a file or a folder, so nothing was copied."

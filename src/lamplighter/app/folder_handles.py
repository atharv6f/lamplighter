"""Opens one folder of this Mac for the length of a call, and undoes in it."""

import contextlib
import errno
import fcntl
import os
from collections.abc import Generator

from lamplighter.adapters.builtin_tools import (
    BuiltinUndoer,
    WorkFolder,
    open_work_folder,
)
from lamplighter.app.opened_folders import FolderGone, UndoerOn
from lamplighter.ports import BlobStore, Undoer


def path_on_disk(path: str) -> str:
    """Give the folder's real path, spelled as the disk spells it.

    A Mac's disk takes `~/documents` for `~/Documents`, so the text of a path
    doesn't say which name a folder has. Raises OSError when there is no
    folder at the path.
    """
    handle = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        # Only a Mac has this call, and only there two spellings are one name.
        path_of: int | None = getattr(fcntl, "F_GETPATH", None)
        if path_of is not None:
            found = fcntl.fcntl(handle, path_of, b"\0" * 1024)
            return os.fsdecode(found.rstrip(b"\0"))
        return os.path.realpath(path)
    finally:
        os.close(handle)


@contextlib.contextmanager
def handle_on(path: str) -> Generator[WorkFolder]:
    """Give a handle on the folder, closed at the end.

    You opened the folder at this very path. When a link has since been put
    in its place, or on the way to it, FolderGone is raised and nothing is read.
    """
    if os.path.realpath(path) != path:
        raise FolderGone(errno.ELOOP, "a link stands in its place now")
    try:
        folder = open_work_folder(path)
    except OSError as error:
        raise FolderGone(error.errno, error.strerror) from error
    try:
        yield folder
    finally:
        folder.close()


def undoer_on(blobs: BlobStore) -> UndoerOn:
    """Give what undoes in one folder, with the old copies in `blobs`."""

    @contextlib.contextmanager
    def opened(path: str) -> Generator[Undoer]:
        with handle_on(path) as folder:
            yield BuiltinUndoer(folder, blobs)

    return opened

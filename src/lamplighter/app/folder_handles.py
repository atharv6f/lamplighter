"""Opens one folder of this Mac for the length of a call, and undoes in it."""

import contextlib
import errno
import os
from collections.abc import Generator

from lamplighter.adapters.builtin_tools import (
    BuiltinUndoer,
    WorkFolder,
    open_work_folder,
)
from lamplighter.app.opened_folders import UndoerOn
from lamplighter.ports import BlobStore, Undoer


@contextlib.contextmanager
def handle_on(path: str) -> Generator[WorkFolder]:
    """Give a handle on the folder, closed at the end.

    You opened the folder at this very path. When a link has since been put
    in its place, or on the way to it, OSError is raised and nothing is read.
    """
    if os.path.realpath(path) != path:
        raise OSError(errno.ELOOP, "a link stands in its place now")
    folder = open_work_folder(path)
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

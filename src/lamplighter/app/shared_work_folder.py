"""One handle on a work folder, shared by every set of tools built on it."""

import errno

from lamplighter.adapters.builtin_tools import WorkFolder, open_work_folder


class SharedWorkFolder:
    """The handle on one work folder, opened at the first ask and given to each after.

    A chat or the service builds the tools of each config a run takes, and
    every config works in the place's one work folder. Each set takes its
    handle from here, so the process holds one handle on the folder however
    many configs it builds, and an always-on service does not creep toward
    the limit on open files with each new config. The folder is made after
    the parts are built, so the handle is opened at the first ask, which
    raises OSError when the folder cannot be opened.

    `close` closes the handle for every set at once. A walk that starts
    after is refused, and so is an ask, so no handle is opened again once
    the process is done with the folder.
    """

    def __init__(self, root: str) -> None:
        """Share a handle on the folder at `root`, a resolved path."""
        self._root = root
        self._opened: WorkFolder | None = None
        self._closed = False

    def opened(self) -> WorkFolder:
        """Give the handle, opening it at the first ask."""
        if self._closed:
            raise OSError(errno.EBADF, "The work folder's handle is closed.")
        if self._opened is None:
            self._opened = open_work_folder(self._root)
        return self._opened

    def close(self) -> None:
        """Close the handle, if it was opened. Calling it again does nothing."""
        self._closed = True
        if self._opened is not None:
            self._opened.close()

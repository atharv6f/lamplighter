"""Lock a copy's protected files with the disk's own immutable flag.

A wall's profile slows with each path it names, so the files the copy's
head has are kept by the disk instead: a file with the user immutable
flag cannot be written, renamed, removed or linked to, and the wall
refuses every command the change of a flag.
"""

import os
import stat
import sys
from collections.abc import Iterable


def lock_files(paths: Iterable[str]) -> str | None:
    """Set the immutable flag on each file or link, and give why one could not be.

    A path that is already locked is left as it is, so this can run before
    every command. A link is locked itself, never what it leads to.
    """
    if sys.platform != "darwin":
        return f"Files are locked only on macOS, and this is {sys.platform}."
    for path in paths:
        try:
            flags = os.lstat(path).st_flags
            if not flags & stat.UF_IMMUTABLE:
                os.chflags(path, flags | stat.UF_IMMUTABLE, follow_symlinks=False)
        except OSError as error:
            return f"The protected file {path} could not be locked: {error.strerror}."
    return None

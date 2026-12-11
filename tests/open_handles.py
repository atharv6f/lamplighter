"""Counts the handles this process holds open on a folder, to see one left open."""

import os
from pathlib import Path

# Each handle this process holds, listed by its number, on macOS and Linux.
_HANDLES = "/dev/fd"


def handles_on(folder: Path) -> int:
    """Give how many handles this process holds open on `folder`."""
    wanted = os.stat(folder)
    count = 0
    for name in os.listdir(_HANDLES):
        try:
            seen = os.fstat(int(name))
        except OSError:
            # The handle that listed the folder is listed too, and is
            # closed by the time it is looked at.
            continue
        if (seen.st_dev, seen.st_ino) == (wanted.st_dev, wanted.st_ino):
            count += 1
    return count

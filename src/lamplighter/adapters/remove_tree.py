"""Removing a folder an agent wrote in, even where it took away the write bit.

A folder of the copy whose mode the agent set to 0 cannot be listed or
emptied, and a file with the Mac's immutable flag, as the wall locks a
protected one, cannot be removed, so a plain removal stops there and
leaves the copy behind.
"""

import contextlib
import os
import shutil
import sys


def remove_tree(path: str) -> bool:
    """Remove the folder at `path`, and say whether it is gone.

    A link found in the folder is removed, never what it leads to. Only
    for a folder no other process can write: one that put a link in place
    of a folder while the walk runs could lead it to a folder of yours.
    """
    if not os.path.lexists(path):
        return True
    with contextlib.suppress(OSError):
        shutil.rmtree(path)
    if os.path.lexists(path):
        _open_up(path)
        shutil.rmtree(path, ignore_errors=True)
    return not os.path.lexists(path)


def _open_up(top: str) -> None:
    """Give the owner back every bit on each folder under `top`, and clear flags."""
    # A list, not a call per folder, so a deep tree cannot pass Python's
    # limit on calls within calls.
    waiting = [top]
    while waiting:
        folder = waiting.pop()
        # An immutable folder's mode cannot be changed, so its flags go first.
        _clear_flags(folder)
        with contextlib.suppress(OSError):
            os.chmod(folder, 0o700, follow_symlinks=False)
            with os.scandir(folder) as found:
                for entry in found:
                    if entry.is_dir(follow_symlinks=False):
                        waiting.append(entry.path)
                    else:
                        _clear_flags(entry.path)


def _clear_flags(path: str) -> None:
    # Only a Mac sets them here. A link's own flags are cleared, never
    # those of what it leads to.
    if sys.platform == "darwin":
        with contextlib.suppress(OSError):
            os.chflags(path, 0, follow_symlinks=False)

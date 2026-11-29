"""Removes what a kill left in one of the screen's folders: whatever no row names."""

import shutil
from collections.abc import Collection
from pathlib import Path


def remove_leftovers(folder: Path, kept: Collection[str]) -> None:
    """Remove every entry of `folder` whose name is not in `kept`.

    Call it only while holding the screen's lock, so no other command is
    writing there. A folder goes whole, and anything else, as a `.DS_Store`
    Finder writes, is unlinked.
    """
    for entry in folder.iterdir() if folder.is_dir() else ():
        if entry.name not in kept:
            remove_entry(entry)


def remove_entry(entry: Path) -> None:
    """Remove a folder whole, or unlink anything else, a link to a folder too."""
    if entry.is_dir() and not entry.is_symlink():
        shutil.rmtree(entry)
    else:
        entry.unlink()

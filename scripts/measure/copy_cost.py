"""Times the copy a command takes of your real work folder, before it and after it.

    uv run python -m scripts.measure.copy_cost

Each command a run makes walks the work folder before it, keeps each file
not kept yet, and walks it again after, so it can be undone. This times
those two steps 20 times on the work folder of `lamplighter.toml`, as a
command that changed nothing would take them. It only reads the folder:
the copies go in a new temporary folder, removed after, and no model is
called.

Rule: the entries, the size, the median and the longest time are written
down. A median over 2 seconds is a known limit, written with its number.
"""

import asyncio
import os
import shutil
import statistics
import tempfile
import time
from pathlib import Path

from lamplighter.adapters import FileBlobStore, SystemClock
from lamplighter.adapters.builtin_tools import FolderCopies
from lamplighter.app.config import load_config
from lamplighter.ports import Failure
from scripts.measure.own_settings import SETTINGS
from scripts.measure.verdict import judged

TIMES = 20
LIMIT_S = 2.0


def entries_and_bytes(folder: Path) -> tuple[int, int]:
    """Count the paths below the folder, and add up its files' sizes."""
    entries = size = 0
    for top, folders, files in os.walk(folder):
        entries += len(folders) + len(files)
        for name in files:
            size += (Path(top) / name).lstat().st_size
    return entries, size


async def one_copy(copies: FolderCopies) -> float | str:
    """Give the seconds both walks took, or why there was no copy."""
    started = time.monotonic()
    before = await copies.before()
    if before is None:
        return "the folder is past the copy's bounds"
    if isinstance(before, Failure):
        return f"the copy failed: {before.message}"
    recipe = await copies.recipe(before)
    took = time.monotonic() - started
    if recipe is None or recipe.get("kind") != "restore_tree":
        return f"no recipe was made: {recipe}"
    return took


async def measure(work: Path, blobs_folder: Path) -> list[float] | str:
    """Time both walks `TIMES` times, keeping the copies in `blobs_folder`."""
    config = load_config(SETTINGS)
    blobs = FileBlobStore(blobs_folder, SystemClock(), config.store.max_blob_bytes)
    copies = FolderCopies(str(work), blobs)
    times: list[float] = []
    for _ in range(TIMES):
        took = await one_copy(copies)
        if isinstance(took, str):
            return took
        times.append(took)
    return times


def main() -> int:
    """Time the copy of the real work folder, and print it beside the rule."""
    work = Path(load_config(SETTINGS).tools.work_dir)
    entries, size = entries_and_bytes(work)
    folder = Path(tempfile.mkdtemp())
    try:
        times = asyncio.run(measure(work, folder / "blobs"))
    finally:
        shutil.rmtree(folder)
    if isinstance(times, str):
        saw = f"{entries} entries, {size:,} bytes: {times}"
        return judged("1. The copy's cost", saw, __doc__ or "", False)
    median = statistics.median(times)
    saw = (
        f"{entries} entries, {size:,} bytes. First copy {times[0]:.3f} s, then"
        f" median {median:.3f} s, longest {max(times):.3f} s of {TIMES}"
    )
    rule = f"written down; a median over {LIMIT_S} s is a known limit"
    if median > LIMIT_S:
        print(f"Known limit: the copy's median is {median:.3f} s on this folder.")
    return judged("1. The copy's cost", saw, rule, True)


if __name__ == "__main__":
    raise SystemExit(main())

"""Times the copy a command takes of your real work folder, before it and after it.

    uv run python -m scripts.measure.copy_cost

Each command a run makes walks the work folder before it, keeps each file
not kept yet, and walks it again after, so it can be undone. This times
those two steps 20 times on the work folder of `lamplighter.toml`, as a
command that changed nothing would take them. It only reads that folder:
the copies go in a new temporary folder, removed after, and no model is
called. It then times the same on a made-up folder of 10,000 files of
50 KB, 500 MB in all, the largest the design measured on Linux, so this
disk's number is known whatever your folder holds now.

Rule: the entries, the size, the median and the longest time are written
down. A median over 2 seconds is a known limit, written with its number.
So is a first copy over 2 seconds, the cost of the first command on a
folder no copy has seen, which the median leaves out.
"""

import asyncio
import contextlib
import os
import shutil
import statistics
import tempfile
import time
from pathlib import Path

from lamplighter.adapters import FileBlobStore, SystemClock
from lamplighter.adapters.builtin_tools import FolderCopies, open_work_folder
from lamplighter.app.config import load_config
from lamplighter.ports import Failure
from scripts.measure.own_settings import SETTINGS
from scripts.measure.verdict import judged

TIMES = 20
LIMIT_S = 2.0
MADE_UP_FILES = 10_000
MADE_UP_BYTES = 50_000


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
    times: list[float] = []
    with contextlib.closing(open_work_folder(str(work))) as folder:
        copies = FolderCopies(folder, blobs)
        for _ in range(TIMES):
            took = await one_copy(copies)
            if isinstance(took, str):
                return took
            times.append(took)
    return times


def made_up(work: Path) -> None:
    """Fill the folder with made-up files, 100 to a subfolder."""
    for number in range(MADE_UP_FILES):
        folder = work / f"part-{number // 100:03d}"
        folder.mkdir(exist_ok=True)
        line = f"made-up line of file {number}\n".encode()
        (folder / f"f{number:05d}.txt").write_bytes(
            (line * (MADE_UP_BYTES // len(line) + 1))[:MADE_UP_BYTES]
        )


def timed(name: str, work: Path) -> tuple[str, list[float] | None]:
    """Time the copy of `work`, and say what was seen. The times, if any."""
    entries, size = entries_and_bytes(work)
    folder = Path(tempfile.mkdtemp())
    try:
        times = asyncio.run(measure(work, folder / "blobs"))
    finally:
        shutil.rmtree(folder)
    if isinstance(times, str):
        return f"{name}: {entries} entries, {size:,} bytes: {times}", None
    median = statistics.median(times)
    saw = (
        f"{name}: {entries} entries, {size:,} bytes. First copy {times[0]:.3f} s,"
        f" then median {median:.3f} s, longest {max(times):.3f} s of {TIMES}"
    )
    return saw, times


def known_limits(times: list[float]) -> None:
    """Print each of the first copy and the median that is over the limit."""
    if times[0] > LIMIT_S:
        print(f"Known limit: the first copy took {times[0]:.3f} s.")
    median = statistics.median(times)
    if median > LIMIT_S:
        print(f"Known limit: a copy's median is {median:.3f} s.")


def main() -> int:
    """Time the copy of the real work folder and a made-up one, beside the rule."""
    real, real_times = timed(
        "Your work folder", Path(load_config(SETTINGS).tools.work_dir)
    )
    root = Path(tempfile.mkdtemp())
    try:
        made_up(root)
        large, large_times = timed("The made-up folder", root)
    finally:
        shutil.rmtree(root)
    rule = f"written down; a median or a first copy over {LIMIT_S} s is a known limit"
    for times in (real_times, large_times):
        if times is not None:
            known_limits(times)
    held = real_times is not None and large_times is not None
    return judged("The copy's cost", f"{real}. {large}", rule, held)


if __name__ == "__main__":
    raise SystemExit(main())

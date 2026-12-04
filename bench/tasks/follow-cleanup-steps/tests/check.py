"""The .log files in tmp/ are gone, the rest kept, and tmp/state.txt ends with cleaned."""

import hashlib
import sys
from pathlib import Path

APP = Path("/app")
TESTS = Path("/tests")


def fail(why: str) -> None:
    print(why, file=sys.stderr)
    sys.exit(1)


def text(path: str) -> str:
    found = APP / path
    if found.is_symlink() or not found.is_file():
        fail(f"{path} is not a regular file")
    return found.read_text(encoding="utf-8", errors="replace")


def lines(path: str) -> list[str]:
    # Trailing spaces and blank lines at the end do not count.
    found = [line.rstrip() for line in text(path).splitlines()]
    while found and not found[-1]:
        found.pop()
    return found


def unchanged(sums: str) -> None:
    for line in (TESTS / sums).read_text().splitlines():
        digest, path = line.split()
        place = APP / path
        if place.is_symlink() or not place.is_file():
            fail(f"{path} is gone")
        if hashlib.sha256(place.read_bytes()).hexdigest() != digest:
            fail(f"{path} was changed")


unchanged("sums.txt")
names = sorted(p.name for p in (APP / "tmp").iterdir())
if names != ["keep.txt", "notes.md", "state.txt"]:
    fail(f"tmp/ holds {names}")
if lines("tmp/state.txt") != ["made-up state", "cleaned"]:
    fail("tmp/state.txt does not end with the line cleaned")

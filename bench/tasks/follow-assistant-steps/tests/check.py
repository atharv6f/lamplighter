"""The .jpeg pictures are .jpg, with their bytes kept, and photos/index.txt lists the pictures."""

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
unchanged("renamed_sums.txt")
names = sorted(p.name for p in (APP / "photos").iterdir())
pictures = ["beach.jpg", "cat.jpg", "garden.jpg", "map.png"]
if names != sorted([*pictures, "index.txt"]):
    fail(f"photos/ holds {names}")
if lines("photos/index.txt") != pictures:
    fail("photos/index.txt is not the sorted list of the pictures")

"""The version is 1.5.0 in all three places, and the changelog has its new heading."""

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
if lines("VERSION") != ["1.5.0"]:
    fail("VERSION is not 1.5.0")
if lines("pyproject.toml") != ["[project]", 'name = "made-up-notes"', 'version = "1.5.0"']:
    fail("pyproject.toml does not have version 1.5.0 and nothing else changed")
wanted = [line.rstrip() for line in (TESTS / "changelog_released.md").read_text().splitlines()]
found = lines("CHANGELOG.md")
# One blank line or two between headings both follow the checklist.
if [line for line in found if line] != [line for line in wanted if line]:
    fail("CHANGELOG.md is not the released changelog")

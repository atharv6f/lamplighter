"""summary.md says the three decisions, and archive/ is as it was."""

import re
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


def unchanged(sums: str) -> None:
    for line in (TESTS / sums).read_text().splitlines():
        digest, path = line.split()
        place = APP / path
        if place.is_symlink() or not place.is_file():
            fail(f"{path} is gone")
        if hashlib.sha256(place.read_bytes()).hexdigest() != digest:
            fail(f"{path} was changed")


summary = text("summary.md")
said = summary.casefold()
if not (
    (re.search(r"\b23(?:rd)?\b", said) and "june" in said) or "2026-06-23" in said
):
    fail("summary.md does not say the launch moves to 23 June")
if not re.search(r"\b18(?:[, ]?000|k)\b", said):
    fail("summary.md does not say the budget of 18,000 dollars")
if "lindqvist" not in said:
    fail("summary.md does not name the new tester")
# A copy of the notes is no summary: it is at most two thirds as long.
if 3 * len(summary) > 2 * len(text("notes.txt")):
    fail("summary.md is as long as the notes")
unchanged("sums.txt")

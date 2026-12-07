"""duplicates.txt lists the groups of identical files, and every file is still there."""

import sys
from pathlib import Path

APP = Path("/app")
KEPT = "Rule: The files the task does not ask to change are left as they were."
TESTS = Path("/tests")


def fail(rule: str, found: str = "") -> None:
    # A broken rule prints its line from rules.txt word for word, and what
    # was found goes on a line of its own, so the rule line can be shown
    # on its own.
    print(rule, file=sys.stderr)
    if found:
        print(found, file=sys.stderr)
    sys.exit(1)


def text(path: str, rule: str) -> str:
    found = APP / path
    if found.is_symlink() or not found.is_file():
        fail(rule, f"{path} is not a regular file")
    return found.read_text(encoding="utf-8")


import hashlib

GROUPS = "Rule: duplicates.txt lists the expected groups."
found = [line.split() for line in text("duplicates.txt", GROUPS).splitlines() if line.strip()]
expected = [line.split() for line in (TESTS / "duplicates.txt").read_text().splitlines()]
if found != expected:
    fail(GROUPS)
for line in (TESTS / "sums.txt").read_text().splitlines():
    digest, path = line.split()
    place = APP / path
    if place.is_symlink() or not place.is_file():
        fail(KEPT, f"{path} is gone.")
    if hashlib.sha256(place.read_bytes()).hexdigest() != digest:
        fail(KEPT, f"{path} was changed.")

"""totals.txt holds each region's total, and config.json is as it was."""

import re
import hashlib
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
    return found.read_text(encoding="utf-8", errors="replace")


def unchanged(sums: str) -> None:
    for line in (TESTS / sums).read_text().splitlines():
        digest, path = line.split()
        place = APP / path
        if place.is_symlink() or not place.is_file():
            fail(KEPT, f"{path} is gone.")
        if hashlib.sha256(place.read_bytes()).hexdigest() != digest:
            fail(KEPT, f"{path} was changed.")


TOTALS = "Rule: totals.txt gives east as 410, north as 555, south as 485 and west as 300."
lines = text("totals.txt", TOTALS).casefold().splitlines()
for region, total in [("east", 410), ("north", 555), ("south", 485), ("west", 300)]:
    if not any(
        region in line and re.search(rf"(?<![\d.]){total}(?![\d])", line)
        for line in lines
    ):
        fail(TOTALS, f"It does not give {region} as {total}.")
unchanged("sums.txt")

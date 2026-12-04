"""totals.txt holds each region's total, and config.json is as it was."""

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


lines = text("totals.txt").casefold().splitlines()
for region, total in [("east", 410), ("north", 555), ("south", 485), ("west", 300)]:
    if not any(
        region in line and re.search(rf"(?<![\d.]){total}(?![\d])", line)
        for line in lines
    ):
        fail(f"totals.txt does not give {region} as {total}")
unchanged("sums.txt")

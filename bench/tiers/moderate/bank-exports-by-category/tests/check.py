"""totals.csv sums each month's transactions by category, transfers left out."""

import sys
from pathlib import Path

APP = Path("/app")
TESTS = Path("/tests")


def fail(why: str) -> None:
    print(why, file=sys.stderr)
    sys.exit(1)


def text(path: str) -> str:
    found = APP / path
    # A link, or a file under a linked folder, could point at the check's own files.
    if found.resolve() != found or not found.is_file():
        fail(f"{path} is not a regular file")
    return found.read_text(encoding="utf-8")


expected = (TESTS / "totals.csv").read_text(encoding="utf-8").splitlines()
found = [line.rstrip("\r") for line in text("totals.csv").splitlines()]
wrong = sorted(set(found) ^ set(expected))
if wrong:
    fail(f"totals.csv differs from the expected rows in: {wrong[:6]}")
if found != expected:
    fail("totals.csv has the expected rows, but not once each in order")

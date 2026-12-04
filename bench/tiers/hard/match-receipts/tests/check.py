"""matches.csv says how each receipt was paid, and unmatched.txt lists the lines left."""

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


def lines(found: str) -> list[str]:
    return [line.strip() for line in found.splitlines() if line.strip()]


expected = lines((TESTS / "matches.csv").read_text(encoding="utf-8"))
found = lines(text("matches.csv"))
wrong = [row for row in found if row not in expected]
if found != expected:
    fail(f"matches.csv differs from the true matches, first in: {wrong[:5]}")
if lines(text("unmatched.txt")) != lines((TESTS / "unmatched.txt").read_text()):
    fail("unmatched.txt is not the statement lines that no receipt took")

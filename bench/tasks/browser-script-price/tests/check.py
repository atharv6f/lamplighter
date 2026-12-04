"""answer.txt holds the price the page's script writes: 42."""

import sys
from pathlib import Path

APP = Path("/app")


def fail(why: str) -> None:
    print(why, file=sys.stderr)
    sys.exit(1)


def text(path: str) -> str:
    found = APP / path
    if found.is_symlink() or not found.is_file():
        fail(f"{path} is not a regular file")
    return found.read_text(encoding="utf-8")


if text("answer.txt").strip() != "42":
    fail("answer.txt does not hold the price 42")

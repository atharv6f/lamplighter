"""answer.txt holds the Arc lamp's power as its specs page writes it."""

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


if text("answer.txt").strip() != "40 W":
    fail("answer.txt does not hold 40 W")

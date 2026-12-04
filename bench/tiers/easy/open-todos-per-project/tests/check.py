"""open.csv counts each project's open items across the notes, sorted by name."""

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


expected = (TESTS / "open.csv").read_text(encoding="utf-8").splitlines()
found = [line.rstrip("\r") for line in text("open.csv").splitlines()]
if found != expected:
    fail("open.csv is not the expected one:\n" + "\n".join(found))

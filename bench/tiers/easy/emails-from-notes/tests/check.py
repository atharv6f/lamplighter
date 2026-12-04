"""emails.txt lists each address of the notes once, in lowercase, sorted."""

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


expected = (TESTS / "emails.txt").read_text(encoding="utf-8").splitlines()
found = text("emails.txt").splitlines()
missing = sorted(set(expected) - set(found))
extra = sorted(set(found) - set(expected))
if missing or extra:
    fail(f"emails.txt misses {missing} and has others {extra}")
if found != expected:
    fail("emails.txt is not one address per line, once each, in byte order")

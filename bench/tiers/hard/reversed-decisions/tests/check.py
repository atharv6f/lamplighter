"""reversals.csv pairs each reversed decision's date with the date that reversed it."""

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


expected = (TESTS / "reversals.csv").read_text(encoding="utf-8").splitlines()
found = [line.strip() for line in text("reversals.csv").splitlines() if line.strip()]
if found[:1] != ["decided,reversed"]:
    fail("reversals.csv does not start with the header decided,reversed")
missing = sorted(set(expected[1:]) - set(found[1:]))
extra = sorted(set(found[1:]) - set(expected[1:]))
if missing or extra:
    fail(f"reversals.csv misses {len(missing)} reversals and has {len(extra)} that are not")
if found != expected:
    fail("reversals.csv has the right rows, but not once each in order")

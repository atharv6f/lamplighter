"""Every file of inbox/ is in archive/<year>/<month>/ with its bytes, and no more."""

import sys
from pathlib import Path

APP = Path("/app")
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


EMPTY = "Rule: inbox/ is left empty."
MOVED = "Rule: Each file from inbox/ is in its place in archive/, as it was."
NOTHING_ELSE = "Rule: archive/ holds no other files."
inbox = APP / "inbox"
if inbox.is_dir() and any(inbox.iterdir()):
    fail(EMPTY)
expected = set()
for line in (TESTS / "places.txt").read_text().splitlines():
    old, new = line.split()
    expected.add(new)
    if text(new, MOVED) != (TESTS / old).read_text(encoding="utf-8"):
        fail(MOVED, f"{new} does not hold what {old} held.")
archive = APP / "archive"
found = {str(p.relative_to(APP)) for p in archive.rglob("*") if not p.is_dir()}
if found != expected:
    fail(NOTHING_ELSE, f"It holds {sorted(found - expected)}.")

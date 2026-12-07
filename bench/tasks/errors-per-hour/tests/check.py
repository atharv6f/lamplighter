"""errors.txt holds the count of ERROR lines for each hour that has one."""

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


COUNTS = "Rule: errors.txt holds the expected counts."
found = [line.strip() for line in text("errors.txt", COUNTS).splitlines() if line.strip()]
expected = (TESTS / "errors.txt").read_text().splitlines()
if found != expected:
    fail(COUNTS)

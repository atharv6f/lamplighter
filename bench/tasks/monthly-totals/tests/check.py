"""totals.csv holds the header and one total per month, in order."""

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


import csv

ROWS = "Rule: totals.csv holds the expected rows."
found = [row for row in csv.reader(text("totals.csv", ROWS).splitlines()) if row]
expected = list(csv.reader((TESTS / "totals.csv").read_text().splitlines()))
if [[cell.strip() for cell in row] for row in found] != expected:
    fail(ROWS)

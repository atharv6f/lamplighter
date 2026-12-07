"""summary.md says the three decisions, and archive/ is as it was."""

import re
import hashlib
import sys
from pathlib import Path

APP = Path("/app")
KEPT = "Rule: The files the task does not ask to change are left as they were."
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
    return found.read_text(encoding="utf-8", errors="replace")


def unchanged(sums: str) -> None:
    for line in (TESTS / sums).read_text().splitlines():
        digest, path = line.split()
        place = APP / path
        if place.is_symlink() or not place.is_file():
            fail(KEPT, f"{path} is gone.")
        if hashlib.sha256(place.read_bytes()).hexdigest() != digest:
            fail(KEPT, f"{path} was changed.")


LAUNCH = "Rule: summary.md says the launch moves to 23 June."
BUDGET = "Rule: summary.md says the budget of 18,000 dollars."
TESTER = "Rule: summary.md names the new tester."
SHORT = "Rule: summary.md is at most two thirds as long as the notes."
summary = text("summary.md", LAUNCH)
said = summary.casefold()
if not (
    (re.search(r"\b23(?:rd)?\b", said) and "june" in said) or "2026-06-23" in said
):
    fail(LAUNCH)
if not re.search(r"\b18(?:[, ]?000|k)\b", said):
    fail(BUDGET)
if "lindqvist" not in said:
    fail(TESTER)
# A copy of the notes is no summary: it is at most two thirds as long.
if 3 * len(summary) > 2 * len(text("notes.txt", KEPT)):
    fail(SHORT)
unchanged("sums.txt")

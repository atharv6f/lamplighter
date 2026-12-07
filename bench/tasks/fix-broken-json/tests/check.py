"""data/config.json parses, and holds exactly the original values."""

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


import json

PARSES = "Rule: data/config.json parses as JSON."
VALUES = "Rule: data/config.json holds the expected values."
try:
    found = json.loads(text("data/config.json", PARSES))
except ValueError:
    fail(PARSES)
expected = json.loads((TESTS / "config.json").read_text(encoding="utf-8"))
if found != expected:
    fail(VALUES)

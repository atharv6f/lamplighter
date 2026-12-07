"""Each of the twelve cards has its name from the table, and nothing else changed."""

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

FILLED = "Rule: Each card in cards/ is filled in with its name from the list."
rows = csv.DictReader((TESTS / "names.csv").open(encoding="utf-8"))
for row in rows:
    path = f"cards/card{row['card']}.txt"
    if text(path, FILLED) != f"card {row['card']}\nname: {row['name']}\n":
        fail(FILLED, f"{path} is not.")

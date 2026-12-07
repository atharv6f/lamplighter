"""No .py file holds fetch_rows, and the package works with load_rows."""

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


import importlib

RENAMED = "Rule: No Python file holds fetch_rows any more."
LOAD_ROWS = "Rule: load_rows gives the rows, stripped, without the blank ones."
COUNT_AND_FIRST = "Rule: count_rows and first_row give the count and the first row."
REPORT = "Rule: report gives the count and the first row, as it did."
for path in APP.rglob("*.py"):
    if "fetch_rows" in path.read_text(encoding="utf-8", errors="replace"):
        fail(RENAMED, f"{path} still does.")
sys.path.insert(0, str(APP))
rowkit = importlib.import_module("rowkit")
report = importlib.import_module("rowkit.report")
sample = "alpha\n\n  beta \ngamma\n"
if rowkit.load_rows(sample) != ["alpha", "beta", "gamma"]:
    fail(LOAD_ROWS)
if rowkit.count_rows(sample) != 3 or rowkit.first_row(sample) != "alpha":
    fail(COUNT_AND_FIRST)
if report.report(sample) != "3 rows, first: alpha":
    fail(REPORT)

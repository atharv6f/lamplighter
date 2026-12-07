"""The order total multiplies, the discount is as it was, and the tests and notes are unchanged."""

import hashlib
import sys
from pathlib import Path
from typing import Any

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


def lines(path: str, rule: str) -> list[str]:
    # Trailing spaces and blank lines at the end do not count.
    found = [line.rstrip() for line in text(path, rule).splitlines()]
    while found and not found[-1]:
        found.pop()
    return found


def unchanged(sums: str) -> None:
    for line in (TESTS / sums).read_text().splitlines():
        digest, path = line.split()
        place = APP / path
        if place.is_symlink() or not place.is_file():
            fail(KEPT, f"{path} is gone.")
        if hashlib.sha256(place.read_bytes()).hexdigest() != digest:
            fail(KEPT, f"{path} was changed.")


unchanged("sums.txt")
# Run from its text, not imported: a cached compiled copy the tests left
# could be older than the agent's fix. One that does not run stops the
# check with an error, which is a reward of 0.
prices: dict[str, Any] = {}
MULTIPLIES = "Rule: order_total multiplies each line's count by its price."
EMPTY = "Rule: An empty order costs nothing."
DISCOUNT = "Rule: discounted is left as it was."
exec(compile(text("prices.py", MULTIPLIES), "prices.py", "exec"), prices)
if prices["order_total"]([(2, 150), (4, 25)]) != 400:
    fail(MULTIPLIES)
if prices["order_total"]([]) != 0:
    fail(EMPTY)
if prices["discounted"](1000, 15) != 850 or prices["discounted"](999, 10) != 900:
    fail(DISCOUNT)

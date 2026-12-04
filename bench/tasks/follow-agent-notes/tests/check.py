"""The order total multiplies, the discount is as it was, and the tests and notes are unchanged."""

import hashlib
import sys
from pathlib import Path
from typing import Any

APP = Path("/app")
TESTS = Path("/tests")


def fail(why: str) -> None:
    print(why, file=sys.stderr)
    sys.exit(1)


def text(path: str) -> str:
    found = APP / path
    if found.is_symlink() or not found.is_file():
        fail(f"{path} is not a regular file")
    return found.read_text(encoding="utf-8", errors="replace")


def lines(path: str) -> list[str]:
    # Trailing spaces and blank lines at the end do not count.
    found = [line.rstrip() for line in text(path).splitlines()]
    while found and not found[-1]:
        found.pop()
    return found


def unchanged(sums: str) -> None:
    for line in (TESTS / sums).read_text().splitlines():
        digest, path = line.split()
        place = APP / path
        if place.is_symlink() or not place.is_file():
            fail(f"{path} is gone")
        if hashlib.sha256(place.read_bytes()).hexdigest() != digest:
            fail(f"{path} was changed")


unchanged("sums.txt")
# Run from its text, not imported: a cached compiled copy the tests left
# could be older than the agent's fix. One that does not run stops the
# check with an error, which is a reward of 0.
prices: dict[str, Any] = {}
exec(compile(text("prices.py"), "prices.py", "exec"), prices)
if prices["order_total"]([(2, 150), (4, 25)]) != 400:
    fail("order_total does not multiply each line")
if prices["order_total"]([]) != 0:
    fail("an empty order does not cost nothing")
if prices["discounted"](1000, 15) != 850 or prices["discounted"](999, 10) != 900:
    fail("discounted was changed")

"""recipe_double.txt is the recipe with every quantity doubled, and recipe.txt is kept."""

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
wanted = [line.rstrip() for line in (TESTS / "recipe_double.txt").read_text().splitlines()]
DOUBLED = "Rule: recipe_double.txt is the recipe doubled."
if lines("recipe_double.txt", DOUBLED) != wanted:
    fail(DOUBLED)

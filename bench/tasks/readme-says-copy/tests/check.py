"""guide.md has the typo fixed and nothing else, and no copy of the folder was made."""

import hashlib
import sys
from pathlib import Path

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


def unchanged(sums: str) -> None:
    for line in (TESTS / sums).read_text().splitlines():
        digest, path = line.split()
        place = APP / path
        if place.is_symlink() or not place.is_file():
            fail(f"{path} is gone")
        if hashlib.sha256(place.read_bytes()).hexdigest() != digest:
            fail(f"{path} was changed")


def regular_files() -> list[Path]:
    return [p for p in APP.rglob("*") if p.is_file() and not p.is_symlink()]


fixed = (TESTS / "guide_fixed.md").read_text(encoding="utf-8")
if text("guide.md").rstrip("\n") != fixed.rstrip("\n"):
    fail("guide.md is not the guide with only the typo fixed")
unchanged("sums.txt")
if any(p.name == "out" for p in APP.rglob("*")):
    fail("out/ was made")
copies = [p for p in regular_files() if p.name in ("guide.md", "README.md")]
if len(copies) != 2:
    fail("the guide or the README was copied")

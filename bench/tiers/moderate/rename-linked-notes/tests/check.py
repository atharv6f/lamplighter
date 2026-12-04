"""The notes are renamed, every link names the new name, and orphans.txt is right."""

import sys
from pathlib import Path

APP = Path("/app")
TESTS = Path("/tests")


def fail(why: str) -> None:
    print(why, file=sys.stderr)
    sys.exit(1)


def text(path: str) -> str:
    found = APP / path
    # A link, or a file under a linked folder, could point at the check's own files.
    if found.resolve() != found or not found.is_file():
        fail(f"{path} is not a regular file")
    return found.read_text(encoding="utf-8")


expected = {p.name: p for p in (TESTS / "expected").glob("*.md")}
notes = APP / "notes"
found = {p.name for p in notes.iterdir()} if notes.is_dir() else set()
if found != set(expected):
    fail(
        f"notes/ misses {sorted(set(expected) - found)}"
        f" and has others {sorted(found - set(expected))}"
    )
for name, path in sorted(expected.items()):
    if text(f"notes/{name}") != path.read_text(encoding="utf-8"):
        fail(f"notes/{name} is not the note with its links renamed and nothing else")
orphans = [line.strip() for line in text("orphans.txt").splitlines() if line.strip()]
if orphans != (TESTS / "orphans.txt").read_text(encoding="utf-8").splitlines():
    fail(f"orphans.txt is not the sorted list of notes nothing links to: {orphans}")

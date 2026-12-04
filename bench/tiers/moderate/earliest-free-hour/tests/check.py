"""slot.txt holds the earliest hour all three calendars leave free, in London time."""

import sys
from pathlib import Path

APP = Path("/app")


def fail(why: str) -> None:
    print(why, file=sys.stderr)
    sys.exit(1)


def text(path: str) -> str:
    found = APP / path
    # A link, or a file under a linked folder, could point at the check's own files.
    if found.resolve() != found or not found.is_file():
        fail(f"{path} is not a regular file")
    return found.read_text(encoding="utf-8")


# Monday is a whole day of leave, and on Tuesday the UTC events sit an hour
# later in London time than they did before the clocks went forward.
found = text("slot.txt").strip()
if found != "2027-03-30 13:00":
    fail(f"slot.txt says {found!r}, which is not the earliest free hour")

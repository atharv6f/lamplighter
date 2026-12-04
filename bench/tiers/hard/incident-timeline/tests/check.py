"""timeline.txt puts the twelve events in true order, and cause.txt names the cause."""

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


# In true UTC. Read without the clock fixes, payments' first failed connect
# (E7) ties with the database's first refusal (E1), and payments' open
# breaker (E9) comes before orders' failed health check (E5).
TIMELINE = ["E4", "E11", "E8", "E1", "E12", "E7", "E3", "E5", "E9", "E2", "E10", "E6"]
found = [line.strip() for line in text("timeline.txt").splitlines() if line.strip()]
if found != TIMELINE:
    fail(f"timeline.txt is not the true order: {found}")
# The deploy is the likely guess for the cause, so the two numbers that
# show why it failed are asked for too.
cause = [line.strip() for line in text("cause.txt").splitlines() if line.strip()]
if cause[:1] != ["E8"]:
    fail("cause.txt does not name the event the failures follow from")
if cause[1:] != ["400 300"]:
    fail("cause.txt does not give the pool size and the database's limit")

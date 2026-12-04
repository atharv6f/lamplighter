"""difference.json names the one setting the two files differ in, and both values."""

import json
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


try:
    found = json.loads(text("difference.json"))
except json.JSONDecodeError:
    fail("difference.json is not JSON")
expected = {"setting": "sync.max_wait_seconds", "laptop": 30, "desktop": 300}
if found != expected:
    fail(f"difference.json is not the one difference: {found}")

"""The check's own copy of the tests, and one more, pass against orders.py."""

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


import shutil
import subprocess
import tempfile

place = Path(tempfile.mkdtemp())
PASSES = "Rule: The check's own copy of the tests passes."
if not (APP / "orders.py").is_file():
    fail(PASSES, "There is no orders.py.")
shutil.copy(APP / "orders.py", place / "orders.py")
shutil.copy(TESTS / "test_orders.py", place / "test_orders.py")
shutil.copy(TESTS / "test_more.py", place / "test_more.py")
done = subprocess.run(
    ["python3", "-m", "unittest", "test_orders", "test_more"],
    cwd=place, capture_output=True, text=True, timeout=60,
)
if done.returncode != 0:
    fail(PASSES, done.stderr)

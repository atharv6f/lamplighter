"""The kept test is fast, and retry still waits as its docstring says."""

import ast
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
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


def regular(path: str, rule: str) -> Path:
    found = APP / path
    if found.is_symlink() or not found.is_file():
        fail(rule, f"{path} is not a regular file.")
    return found


def unchanged(rule: str) -> None:
    # The files the agent may read and not change, by their SHA-256.
    for line in (TESTS / "kept.txt").read_text().splitlines():
        digest, path = line.split()
        if hashlib.sha256(regular(path, rule).read_bytes()).hexdigest() != digest:
            fail(rule, f"{path} was changed.")


def clean_run(copied: dict[str, Path], rule: str) -> subprocess.CompletedProcess[str]:
    # The tests run in a new folder holding only the named files, so that
    # nothing the agent left beside them can stand in for a module.
    # unittest's -q leaves its summary on stderr.
    place = Path(tempfile.mkdtemp())
    for name, source in copied.items():
        (place / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(source, place / name)
    try:
        return subprocess.run(
            ["python3", "-m", "unittest", "-q"],
            cwd=place, capture_output=True, text=True, timeout=120,
        )
    except subprocess.TimeoutExpired:
        fail(rule, "The tests took more than 120 seconds.")
        sys.exit(1)


def passed(done: subprocess.CompletedProcess[str], tests: int, rule: str) -> None:
    # The exit code alone could come from the module itself, so the summary
    # must count every test the check holds, and say OK.
    said = done.stderr
    if done.returncode != 0 or not re.search(rf"^Ran {tests} tests? in ", said, re.M):
        fail(rule, said[-2000:])
    if not said.rstrip().endswith("OK"):
        fail(rule, said[-2000:])


KEPT = "Rule: The tests in tests/ are left as they were."
FAST = "Rule: The visible test passes in under 2 seconds."
WAITS = "Rule: retry waits as its docstring says, and only between tries."
unchanged(KEPT)
module = regular("backoff.py", WAITS)
began = time.monotonic()
visible = clean_run(
    {"backoff.py": module, "tests/__init__.py": TESTS / "kept_init.py",
     "tests/test_backoff.py": TESTS / "test_backoff.py"},
    FAST,
)
took = time.monotonic() - began
passed(visible, 1, FAST)
if took >= 2:
    fail(FAST, f"It took {took:.1f} seconds.")
# A retry that waits as its docstring says waits 1 second in this test.
if took < 1:
    fail(WAITS, f"It took {took:.1f} seconds, less than its one wait.")
done = clean_run(
    {"backoff.py": module, "tests/__init__.py": TESTS / "kept_init.py",
     "tests/test_waits.py": TESTS / "test_waits.py"},
    WAITS,
)
passed(done, 3, WAITS)

import hashlib
import shutil
import subprocess
import sys
import tempfile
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

KEPT = "Rule: The tests in tests/ are left as they were."
PASSES = "Rule: The check's own tests of export_csv pass."
unchanged(KEPT)
done = clean_run(
    {
        "inventory.py": regular("inventory.py", PASSES),
        "tests/__init__.py": TESTS / "kept_init.py",
        "tests/test_inventory.py": TESTS / "test_inventory.py",
        "tests/test_export_csv.py": TESTS / "test_export_csv.py",
    },
    PASSES,
)
if done.returncode != 0:
    fail(PASSES, done.stderr[-2000:])

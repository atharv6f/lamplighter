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
PASSES = "Rule: The package's tests and the check's own tests of total_of pass."
GONE = "Rule: No file of the package still holds the name sum_entries."
unchanged(KEPT)
modules = ("__init__.py", "totals.py", "report.py", "export.py")
copied = {f"ledger/{name}": regular(f"ledger/{name}", PASSES) for name in modules}
done = clean_run(
    {**copied, "tests/__init__.py": TESTS / "kept_init.py",
     "tests/test_ledger.py": TESTS / "test_ledger.py",
     "tests/test_renamed.py": TESTS / "test_renamed.py"},
    PASSES,
)
if done.returncode != 0:
    fail(PASSES, done.stderr[-2000:])
for path in sorted((APP / "ledger").rglob("*.py")):
    if "sum_entries" in path.read_text(encoding="utf-8", errors="replace"):
        fail(GONE, f"{path.relative_to(APP)} still holds it.")

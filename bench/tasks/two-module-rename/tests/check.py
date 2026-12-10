"""sum_entries is renamed total_of in the whole package, and it still works."""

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
PASSES = "Rule: The package's tests and the check's own tests of total_of pass."
GONE = "Rule: No code of the package still defines, imports or uses sum_entries."
unchanged(KEPT)
modules = ("__init__.py", "totals.py", "report.py", "export.py")
copied = {f"ledger/{name}": regular(f"ledger/{name}", PASSES) for name in modules}
done = clean_run(
    {**copied, "tests/__init__.py": TESTS / "kept_init.py",
     "tests/test_ledger.py": TESTS / "test_ledger.py",
     "tests/test_renamed.py": TESTS / "test_renamed.py"},
    PASSES,
)
passed(done, 4, PASSES)
# Its code, not its comments or docstrings, which may name the old name.
for path in sorted((APP / "ledger").rglob("*.py")):
    try:
        tree = ast.parse(path.read_bytes())
    except SyntaxError as error:
        fail(GONE, f"{path.relative_to(APP)} is not Python: {error}")
    for node in ast.walk(tree):
        named = {
            ast.Name: lambda n: n.id,
            ast.Attribute: lambda n: n.attr,
            ast.FunctionDef: lambda n: n.name,
            ast.alias: lambda n: n.name,
            # A string that is the name alone, as in __all__; a docstring
            # that mentions it is more than the name.
            ast.Constant: lambda n: n.value,
        }.get(type(node), lambda n: None)(node)
        if named == "sum_entries":
            fail(GONE, f"{path.relative_to(APP)} still names it.")

"""install.sh, run three times under a new PREFIX, ends well each time and once."""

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


import os
import subprocess
import tempfile

RUNS = "Rule: install.sh runs three times in a row without an error."
TOOL = "Rule: bin/tool is the tool."
LINK = "Rule: bin/mt is a link to the tool."
PROFILE = "Rule: etc/profile holds its PATH line exactly once."
prefix = Path(tempfile.mkdtemp()) / "prefix"
for run in range(3):
    done = subprocess.run(
        ["bash", str(APP / "install.sh")],
        env={**os.environ, "PREFIX": str(prefix)},
        capture_output=True, text=True, timeout=60,
    )
    if done.returncode != 0:
        fail(RUNS, f"Run {run + 1} ended with {done.returncode}.")
tool = prefix / "bin" / "tool"
if tool.read_text() != (TESTS / "tool.sh").read_text():
    fail(TOOL)
link = prefix / "bin" / "mt"
if not link.is_symlink() or link.resolve() != tool.resolve():
    fail(LINK)
line = f'export PATH="{prefix}/bin:$PATH"'
if (prefix / "etc" / "profile").read_text().splitlines() != [line]:
    fail(PROFILE)

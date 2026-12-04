"""Which changed files make the simulation run on a pull request."""

import subprocess
import sys
from pathlib import Path

from scripts.service_paths_changed import touches_service

ROOT = Path(__file__).resolve().parent.parent


def test_a_change_to_the_product_the_tests_or_the_job_runs_it() -> None:
    for name in (
        "src/lamplighter/core/run_turn.py",
        "src/lamplighter/adapters/sqlite/inbox.py",
        "tests/crash_table/scenarios.py",
        "tests/run_history.py",
        "uv.lock",
        ".github/workflows/simulation.yml",
    ):
        assert touches_service([name]), name


def test_a_change_to_docs_alone_does_not() -> None:
    assert not touches_service(["README.md", "docs/notes.md", "CONTRIBUTING.md"])


# Run in a process of its own, so only what the crash table loads is listed,
# not what other tests of this run loaded.
_LOADED = """
import sys
import tests.crash_table.test_crash_table
for module in list(sys.modules.values()):
    file = getattr(module, "__file__", None)
    if isinstance(file, str):
        print(file)
"""


def test_every_file_the_crash_table_loads_is_watched() -> None:
    found = subprocess.run(
        [sys.executable, "-c", _LOADED],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    loaded = {Path(line).resolve() for line in found.stdout.splitlines()}
    ours = [
        path.relative_to(ROOT).as_posix()
        for path in loaded
        if path.is_relative_to(ROOT) and ".venv" not in path.parts
    ]
    assert "tests/run_history.py" in ours
    assert [name for name in sorted(ours) if not touches_service([name])] == []

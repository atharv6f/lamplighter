"""A test run raises its limit on open files, as far as the machine allows."""

import resource
import subprocess
import sys
from pathlib import Path

from tests.open_files import OPEN_FILES, open_files_raised

_ROOT = Path(__file__).resolve().parent.parent

# A program started with room for 256 open files, as launchd starts one,
# that raises its limit and says what it is.
_RAISED = (
    "import resource\n"
    "hard = resource.getrlimit(resource.RLIMIT_NOFILE)[1]\n"
    "resource.setrlimit(resource.RLIMIT_NOFILE, (256, hard))\n"
    "from tests.open_files import open_files_raised\n"
    "open_files_raised()\n"
    "print(resource.getrlimit(resource.RLIMIT_NOFILE)[0])\n"
)


def _wanted() -> int:
    hard = resource.getrlimit(resource.RLIMIT_NOFILE)[1]
    return OPEN_FILES if hard == resource.RLIM_INFINITY else min(hard, OPEN_FILES)


def test_a_run_started_with_room_for_256_files_gets_more() -> None:
    said = subprocess.run(
        [sys.executable, "-c", _RAISED],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert int(said.stdout) == _wanted()


def test_a_limit_already_high_enough_is_kept() -> None:
    open_files_raised()
    before = resource.getrlimit(resource.RLIMIT_NOFILE)
    open_files_raised()
    assert resource.getrlimit(resource.RLIMIT_NOFILE) == before
    assert before[0] == resource.RLIM_INFINITY or before[0] >= _wanted()

"""Whether a process still runs, as the kernel answers it."""

import os
import signal
import subprocess
import sys
import time

from tests.process_state import is_running


def _sleeper() -> subprocess.Popen[bytes]:
    return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])


def test_a_process_that_runs_is_running() -> None:
    child = _sleeper()
    try:
        assert is_running(child.pid)
    finally:
        child.kill()
        child.wait()


def test_a_killed_child_not_yet_reaped_is_a_zombie_and_not_running() -> None:
    child = _sleeper()
    os.kill(child.pid, signal.SIGKILL)
    # Until the parent waits, the killed child stays a zombie.
    deadline = time.monotonic() + 5.0
    while is_running(child.pid) and time.monotonic() < deadline:
        time.sleep(0.01)
    try:
        assert not is_running(child.pid)
    finally:
        # Reaped here, whatever the assert said, so no zombie outlives the test.
        assert os.waitpid(child.pid, 0)[0] == child.pid
        child.returncode = -signal.SIGKILL


def test_a_process_that_was_reaped_is_not_running() -> None:
    child = _sleeper()
    child.kill()
    child.wait()
    assert not is_running(child.pid)

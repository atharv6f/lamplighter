"""A throwaway probe on a hosted Mac: what the sandbox's check answers, and the breaks.

Each test fails on purpose, so its output shows in the job's log.
"""

import subprocess
import sys

import pytest

pytestmark = pytest.mark.sandbox


def test_probe_what_the_check_answers() -> None:
    shown = subprocess.run(
        [sys.executable, "-u", "probe_diag.py"], capture_output=True, text=True
    )
    pytest.fail(f"PROBE DIAG\n{shown.stdout}\n{shown.stderr}")


def test_probe_each_break_is_caught() -> None:
    shown = subprocess.run(
        [sys.executable, "-u", "breaks.py", "mac_breaks.json"],
        capture_output=True,
        text=True,
    )
    pytest.fail(f"PROBE BREAKS\n{shown.stdout}\n{shown.stderr[-3000:]}")

"""The Mac is kept awake by `caffeinate` on this process, until it is told to stop."""

import os
import subprocess
import sys
from collections.abc import Callable

import pytest

from lamplighter.app.keep_awake import keep_awake, keep_awake_on_power


def caffeinated(what: str) -> list[str]:
    found = subprocess.run(
        ["/usr/bin/pgrep", "-f", f"caffeinate {what} -w {os.getpid()}"],
        capture_output=True,
        text=True,
        check=False,
    )
    return found.stdout.split()


@pytest.mark.mac
@pytest.mark.parametrize(
    ("start", "what"), [(keep_awake, "-dims"), (keep_awake_on_power, "-s")]
)
def test_caffeinate_runs_on_this_process_until_stopped(
    start: Callable[[], Callable[[], None]], what: str
) -> None:
    assert sys.platform == "darwin"
    assert caffeinated(what) == []
    stop = start()
    try:
        assert len(caffeinated(what)) == 1
    finally:
        stop()
    assert caffeinated(what) == []

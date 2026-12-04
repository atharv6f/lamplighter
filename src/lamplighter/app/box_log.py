"""Copies a trial's request log into its box, where the task's check reads it.

The copy is made by `copy_into_box`, which follows no link the agent left
in the box. The trial copies only after a sweep that ended every process
of the run.
"""

from pathlib import Path

from lamplighter.app.box_copy import copy_into_box
from lamplighter.bench import BoundWord
from lamplighter.ports import Failure

# Where the check finds the log, inside the work folder the task sees as
# /app.
_FOLDER = ".browser"
_FILE = "requests.jsonl"


def copy_log_into_box(log: Path, box: Path) -> BoundWord | Failure | None:
    """Write the log to `work/.browser/requests.jsonl` in `box`, through no link.

    A log that was never made, as when no reader started, is made empty
    first, in the trial's harness folder, which is this process's own: so
    every trial of a task with pages leaves the same file. What the agent
    left in the way gives `unreadable`, and only a log this process cannot
    read is a failure, as `copy_into_box` says.
    """
    if not log.exists():
        log.parent.mkdir(parents=True, exist_ok=True)
        log.touch()
    return copy_into_box({_FILE: log}, box, _FOLDER)

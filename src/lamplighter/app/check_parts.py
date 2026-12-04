"""What the `checks` command runs on, and the store's lock it writes under."""

import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from lamplighter.app.single_instance import lock_store
from lamplighter.ports import Check, Clock, ExperimentLedger, IdSource

STOP_THE_SERVICE = "Stop the service first: lamplighter service stop service."
# The store's folder of checks, `<name>.sh` each.
CHECKS_FOLDER = "checks"


@dataclass(frozen=True, slots=True)
class CheckParts:
    """What the checks command is built from. A test gives its own.

    `checks_dir` is the store's checks folder, and `scratch_dir` the root
    under which each planted case's work folder is copied. `check_in`
    gives a check whose commands run in the work folder it is given.
    `root` is the checkout, whose commit a ledger row names. `work_dir` is
    the work folder that a check or its cases are added from, and `ask`
    reads your answer to a question, one line.
    """

    checks_dir: Path
    store_dir: Path
    scratch_dir: Path
    check_in: Callable[[str], Check]
    ledger: ExperimentLedger
    clock: Clock
    ids: IdSource
    root: Path
    work_dir: str
    ask: Callable[[], str]
    out: TextIO
    errors: TextIO

    def refuse(self, message: str) -> int:
        """Print why the command stops, and give its exit code."""
        print(message, file=self.errors)
        return 1


async def under_store_lock(
    parts: CheckParts, write: Callable[[], Awaitable[int]]
) -> int:
    """Run `write` holding the store's lock, or refuse while another holds it.

    The lock is let go when `write` ends, however it ends.
    """
    held = lock_store(parts.store_dir)
    if held is None:
        return parts.refuse(STOP_THE_SERVICE)
    try:
        return await write()
    finally:
        os.close(held)

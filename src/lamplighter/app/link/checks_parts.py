"""What the checks' handlers are given: the checks, the book, and a try's parts."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from lamplighter.app.worker_lanes import WorkerLanes
from lamplighter.ports import Check, ExperimentLedger, IdSource


@dataclass(frozen=True)
class ChecksParts:
    """Where a check is read from: the store's checks folder, and the bench's book.

    The book holds each try's planted row, whose cases a check shows.
    """

    checks_dir: Path
    ledger: ExperimentLedger


@dataclass(frozen=True)
class CheckRunning:
    """What `app/main.py` builds for a try: a check behind its wall, and its scratch.

    `check_in` gives a check of the checks folder it is given, whose
    commands run in the work folder it is given. `scratch_dir` holds the
    copy of each planted case's folder.
    """

    check_in: Callable[[Path, str], Check]
    scratch_dir: Path


@dataclass(frozen=True)
class CheckTrying:
    """What only the running service gives a try: the check, ids, the code, the lanes.

    `lanes` gives both workers' lanes, which a try holds while it runs,
    or None where there are none yet.
    """

    running: CheckRunning
    ids: IdSource
    code_revision: str
    lanes: Callable[[], WorkerLanes | None]

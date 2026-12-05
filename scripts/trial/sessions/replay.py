"""The `replay` session: the replay's children, each killed where its plan says.

Each child carries the made-up requests on in one folder, from where the
child before it was killed, and dies at its own kill. After the last, a
calm child carries the session on to the end. The children run as plain
processes of this clone, not under launchd. The caller does the folder,
the report and the checks of the store.
"""

import json
import signal
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from lamplighter.ports import JsonObject
from scripts.trial.replay_plan import CALM, ReplayPlan

# How long one child may take. The calm child may make every call left:
# when the kills used up little, most of the fifteen requests' 2 to 4
# calls and a closing reply each, about 60, each of a hosted model's few
# seconds to a minute.
CHILD_S = 3600.0
# The file each child writes its lines to, in the folder.
CHILDREN = "children.jsonl"


@dataclass(frozen=True, slots=True)
class ChildRan:
    """How one child ended: its kill, its exit status, and the lines it wrote.

    `status` is None for a child stopped at its time limit. `said` never
    holds a message's words: a child writes where it died, or the reason
    each run ended.
    """

    kill: str
    status: int | None
    said: tuple[JsonObject, ...]


type RunChild = Callable[[str], ChildRan]


@dataclass(frozen=True, slots=True)
class Played:
    """Each child that ran, in order. The session stops at the first that broke."""

    children: tuple[ChildRan, ...]


def child_runner(module: str, folder: Path, clone: Path) -> RunChild:
    """Give a function that runs `python -m module FOLDER REPORT KILL` from `clone`."""
    report = folder / CHILDREN

    def run(kill: str) -> ChildRan:
        before = len(_lines(report))
        line = [sys.executable, "-m", module, str(folder), str(report), kill]
        try:
            ran = subprocess.run(line, cwd=clone, timeout=CHILD_S, check=False)
        except subprocess.TimeoutExpired:
            return ChildRan(kill, None, tuple(_lines(report)[before:]))
        return ChildRan(kill, ran.returncode, tuple(_lines(report)[before:]))

    return run


def _lines(report: Path) -> list[JsonObject]:
    if not report.exists():
        return []
    return [json.loads(line) for line in report.read_text().splitlines()]


def play_replay(run_child: RunChild, plan: ReplayPlan) -> Played:
    """Run a child for each kill, then a calm one, stopping at one that broke."""
    children: list[ChildRan] = []
    for kill in (*plan.kills, CALM):
        ran = run_child(kill)
        children.append(ran)
        if not died(ran) and not idle(ran):
            break
    return Played(tuple(children))


def died(ran: ChildRan) -> bool:
    """Say whether the child killed itself, with the line that says so."""
    killed = len(ran.said) == 1 and ran.said[0].get("op") == "killed"
    return ran.status == -signal.SIGKILL and killed


def idle(ran: ChildRan) -> bool:
    """Say whether the child carried the session on to the end and said so."""
    finished = len(ran.said) == 1 and ran.said[0].get("op") == "idle"
    return ran.status == 0 and finished

"""Finds what a measurement of coding work left: processes, and files beside the copies.

A process counts as left when its command line names the measurement's
folder, or a tests' run's scratch, or its working folder lies in one. A
wall's process need not name the folder, but it works in a copy or an
export, which do lie in it, or in its run's scratch.
"""

import contextlib
import os
import re
import signal
import subprocess
from pathlib import Path

from lamplighter.adapters.test_runner import SCRATCH_PREFIX
from lamplighter.app.main import TESTS_SCRATCHES

# Where the workspace keeps what is under way: the tests' runs, and the
# folders set aside to be removed. The cache fill clears its own folder
# before it begins, so a fill's is not counted.
FILL_PREFIX = "fill-"
# Where macOS keeps lsof.
LSOF = "/usr/sbin/lsof"


def named_in(listing: str, root: Path) -> dict[int, str]:
    """Give each process of `ps -o pid=,args=` output whose line names `root`."""
    # The folder as a whole path: `<root>-other` names another folder.
    names = re.compile(re.escape(str(root)) + r"(?=/|\s|$)")
    found: dict[int, str] = {}
    for line in listing.splitlines():
        pid, _, args = line.strip().partition(" ")
        if names.search(args) and pid.isdigit():
            found[int(pid)] = args.strip()
    return found


def working_in(listing: str, root: Path) -> dict[int, str]:
    """Give each process of `lsof -d cwd -Fpn` output working in `root`."""
    found: dict[int, str] = {}
    pid = None
    for line in listing.splitlines():
        if line.startswith("p") and line[1:].isdigit():
            pid = int(line[1:])
        elif line.startswith("n") and pid is not None:
            folder = line[1:]
            if folder == str(root) or folder.startswith(f"{root}/"):
                found[pid] = f"works in {folder}"
    return found


def run_scratches(code_dir: Path) -> list[Path]:
    """Give the scratch of each tests' run whose folder is beside the copies.

    A run's scratch is removed before its folder, so a scratch left has its
    run's folder left too. Another instance's runs are never named.
    """
    return [
        Path(TESTS_SCRATCHES, f"{SCRATCH_PREFIX}{name}")
        for name in sorted(_names(code_dir / "checks"))
    ]


def left_processes(*roots: Path) -> dict[int, str]:
    """Give each process, but this one, that names one of `roots` or works in it."""
    named = subprocess.run(
        ["/bin/ps", "-axww", "-o", "pid=,args="], capture_output=True, text=True
    )
    # lsof exits 1 when it lists nothing, which is no failure here.
    cwd = subprocess.run(
        [LSOF, "-a", "-u", str(os.getuid()), "-d", "cwd", "-Fpn"],
        capture_output=True,
        text=True,
    )
    found: dict[int, str] = {}
    for root in roots:
        found |= named_in(named.stdout, root) | working_in(cwd.stdout, root)
    found.pop(os.getpid(), None)
    return found


def end_left(pids: dict[int, str]) -> None:
    """Kill each process left, so the measurement leaves none behind it."""
    for pid in pids:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.kill(pid, signal.SIGKILL)


def left_files(code_dir: Path) -> list[str]:
    """Give each tests' run, removal and wall file left beside the copies.

    A copy keeps its folder, its record and its wall's files, named by its
    id. Nothing else may stay once every run has ended: a tests' run's
    folder and wall, or a folder set aside to be removed.
    """
    copies = _names(code_dir / "copies")
    left = [
        f"checks/{name}"
        for name in _names(code_dir / "checks")
        if not name.startswith(FILL_PREFIX)
    ]
    left += [f"removing/{name}" for name in _names(code_dir / "removing")]
    left += [
        f"walls/{name}"
        for name in _names(code_dir / "walls")
        if name.split(".", 1)[0] not in copies
    ]
    return sorted(left)


def _names(folder: Path) -> set[str]:
    return set(os.listdir(folder)) if folder.is_dir() else set()

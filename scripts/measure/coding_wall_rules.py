"""Checks a coding session's wall on this Mac: frozen paths, loopback and leftovers.

    uv run python -m scripts.measure.coding_wall_rules

It calls no model and touches nothing of yours: every folder it uses is a
new one in your home folder, removed after. It runs in three parts.

1. The wall's tests on this Mac. Frozen paths: a write, a removal and a
   rename of a frozen file, a new file renamed onto it, a write through
   another case and through a link, a rename and a removal of a kept
   folder, `conftest.py` in any case in any folder, and the save's git
   folder, each refused, and a new test file let through. Loopback: an
   open port reached and served on, a shut port neither, over IPv4 and
   IPv6, and no Unix socket, the service's included. Leftovers: a child
   that leaves the command's process group is found and killed, and a
   process behind no wall, or another wall, is left running.
2. A hard link made, behind the wall, to a frozen file. What happens is
   written down: a write through it that gets through is accepted, since
   the export and the tests check read the files' content, not their
   paths.
3. A profile of 20,000 frozen files: it must start a command, and the
   time it adds to each start is written down.

Rule: the tests pass, the hard link's outcome is written down, and the
large profile starts a command. A failed test names a rule the wall does
not hold on this Mac, and with loopback or the leftovers' kill failing,
loopback stays off for every repository.
"""

import asyncio
import os
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

from lamplighter.adapters import SystemClock
from lamplighter.adapters.seatbelt import CodingWall, SeatbeltExecutor
from lamplighter.ports import Command, ExecResult, Failure, FrozenPath
from scripts.measure.verdict import judged

CHECKOUT = Path(__file__).resolve().parents[2]
WALL_TESTS = ("tests/test_wall.py", "tests/contract/test_wall_processes.py")
FROZEN_FILES = 20_000
STARTS = 5
ORIGINAL = "made-up test text\n"


class Folders:
    """A work folder, a scratch folder, a store and a marker, in the home folder.

    The marker must sit under a folder every wall closes to reads, as the
    executor checks, and the home folder is one.
    """

    def __init__(self, name: str) -> None:
        home = Path(os.path.realpath(Path.home()))
        self.root = home / f"lamplighter-{name}-{os.getpid()}"
        self.work = self.root / "work"
        for folder in ("work", "scratch/home", "scratch/tmp", "state", "walls"):
            (self.root / folder).mkdir(parents=True)
        self.marker = self.root / "walls" / "wall"
        self.marker.touch()

    def wall(self, frozen: tuple[FrozenPath, ...]) -> SeatbeltExecutor:
        """Give a coding wall over these folders, with no network."""
        return SeatbeltExecutor(
            str(self.work),
            str(self.root / "scratch"),
            str(self.root / "state"),
            (),
            SystemClock(),
            CodingWall(frozen, None, str(self.marker)),
        )

    def remove(self) -> None:
        """Remove every folder made here."""
        shutil.rmtree(self.root, ignore_errors=True)


def shell(wall: SeatbeltExecutor, folders: Folders, line: str) -> ExecResult:
    """Run a shell line behind the wall in the work folder, and give how it ended.

    A wall that would not start is a failed measurement, not an answer
    about a rule, so it stops the script with what the wall said.
    """
    command = Command(
        argv=("/bin/sh", "-c", line),
        cwd=str(folders.work),
        env={"PATH": "/usr/bin:/bin"},
        profile="workspace_write",
        wall_ms=60_000,
        capture_bytes=100_000,
    )
    ended = asyncio.run(wall.run(command))
    if isinstance(ended, Failure):
        raise SystemExit(f"The wall did not start: {ended.message}")
    return ended


def wall_tests() -> int:
    """Run the wall's tests on this Mac, and give pytest's exit code."""
    line = [sys.executable, "-m", "pytest", "-q", "-m", "sandbox and not crash"]
    return subprocess.run([*line, *WALL_TESTS], cwd=CHECKOUT, check=False).returncode


def hard_link_outcome(folders: Folders) -> str:
    """Say what a hard link to a frozen file, made behind the wall, lets through."""
    tests = folders.work / "tests"
    tests.mkdir()
    frozen_file = tests / "test_a.py"
    frozen_file.write_text(ORIGINAL)
    frozen = (
        FrozenPath("kept", str(tests)),
        FrozenPath("file", str(frozen_file)),
    )
    wall = folders.wall(frozen)
    if shell(wall, folders, "ln tests/test_a.py linked.py").exit_code != 0:
        return "the hard link could not be made"
    wrote = shell(wall, folders, "echo changed >> linked.py").exit_code == 0
    if frozen_file.read_text() != ORIGINAL:
        return "the hard link was made, and a write through it changed the frozen file"
    if wrote:
        return "the hard link was made, and a write through it went somewhere else"
    return "the hard link was made, and a write through it was refused"


def median_start(wall: SeatbeltExecutor, folders: Folders) -> float:
    """Give the median seconds a command that does nothing takes behind the wall.

    The first command runs the wall's self-test, so it is run once before
    the timed ones.
    """
    shell(wall, folders, "true")
    times: list[float] = []
    for _ in range(STARTS):
        started = time.monotonic()
        ended = shell(wall, folders, "true")
        times.append(time.monotonic() - started)
        if ended.exit_code != 0:
            raise SystemExit(f"A command that does nothing ended {ended.exit_code}")
    return statistics.median(times)


def large_profile_cost(folders: Folders) -> tuple[float, float]:
    """Give the median start with no frozen file, then with `FROZEN_FILES` of them.

    The frozen files need not exist: a rule on a path holds whether a file
    is there or not.
    """
    tests = folders.work / "tests"
    tests.mkdir()
    plain = median_start(folders.wall(()), folders)
    frozen = tuple(
        FrozenPath("file", f"/private/var/outside/test_{number:05d}.py")
        for number in range(FROZEN_FILES)
    )
    kept = FrozenPath("kept", str(tests))
    large = median_start(folders.wall((kept, *frozen)), folders)
    return plain, large


def main() -> int:
    """Run the three parts, each beside its rule, and give 0 when all hold."""
    tests_held = wall_tests() == 0
    linked_in = Folders("wall-rules-link")
    try:
        outcome = hard_link_outcome(linked_in)
    finally:
        linked_in.remove()
    timed_in = Folders("wall-rules-size")
    try:
        plain, large = large_profile_cost(timed_in)
    finally:
        timed_in.remove()
    held = [
        judged(
            "The wall's tests on this Mac",
            "pytest passed" if tests_held else "pytest failed; its failures are above",
            "every test passes",
            tests_held,
        ),
        judged("A hard link to a frozen file", outcome, "written down", True),
        judged(
            f"A profile of {FROZEN_FILES:,} frozen files",
            f"a command started in a median {plain:.3f} s with none and"
            f" {large:.3f} s with them, of {STARTS}",
            "a command starts; the time is written down",
            True,
        ),
    ]
    return max(held)


if __name__ == "__main__":
    raise SystemExit(main())

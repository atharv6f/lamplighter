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
3. A profile of as many frozen paths as a copy may have: it must start
   a command, and the time it adds to each start is written down.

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
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from lamplighter.adapters import SystemClock
from lamplighter.adapters.seatbelt import CodingWall, SeatbeltExecutor
from lamplighter.ports import MOST_FROZEN, Command, Failure, FrozenPath
from scripts.measure.verdict import judged

CHECKOUT = Path(__file__).resolve().parents[2]
WALL_TESTS = ("tests/test_wall.py", "tests/contract/test_wall_processes.py")
STARTS = 5
ORIGINAL = "made-up test text\n"


@dataclass(frozen=True, slots=True)
class Folders:
    """A work folder, a scratch folder, a store and a marker, in the home folder.

    The marker must sit under a folder every wall closes to reads, as the
    executor checks, and the home folder is one.
    """

    root: Path

    @property
    def work(self) -> Path:
        """The folder commands run in."""
        return self.root / "work"

    def wall(self, frozen: tuple[FrozenPath, ...]) -> SeatbeltExecutor:
        """Give a coding wall over these folders, with no network."""
        return SeatbeltExecutor(
            str(self.work),
            str(self.root / "scratch"),
            str(self.root / "state"),
            (),
            SystemClock(),
            CodingWall(frozen, None, str(self.root / "walls" / "wall")),
        )


@contextmanager
def made_folders(name: str) -> Generator[Folders]:
    """Make the folders in a new folder of the home folder, and remove it after.

    The new folder is made first and alone, so a name already taken stops
    the script before anything of another's could be removed.
    """
    home = Path(os.path.realpath(Path.home()))
    root = home / f"lamplighter-{name}-{os.getpid()}"
    root.mkdir()
    try:
        for folder in ("work", "scratch/home", "scratch/tmp", "state", "walls"):
            (root / folder).mkdir(parents=True)
        (root / "walls" / "wall").touch()
        yield Folders(root)
    finally:
        shutil.rmtree(root)


def shell(wall: SeatbeltExecutor, folders: Folders, line: str) -> int | str:
    """Run a shell line behind the wall in the work folder, and give its exit code.

    A wall that would not start, and a command a signal or the time limit
    ended, give no answer about a rule: each gives why, as text.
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
        return f"the wall did not start: {ended.message}"
    if ended.exit_code is None:
        return f"`{line}` was ended before it exited"
    return ended.exit_code


def wall_tests() -> int:
    """Run the wall's tests on this Mac, and give pytest's exit code."""
    line = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    line += ["-m", "sandbox and not crash", *WALL_TESTS]
    return subprocess.run(line, cwd=CHECKOUT, check=False).returncode


def linked_write(wall: SeatbeltExecutor, folders: Folders, name: str) -> int | str:
    """Hard link `name` from `linked.py` behind the wall, and write through the link.

    Gives 1 when the link could not be made, 0 when it was made and the
    write went through, 2 when the write was refused, or why there was
    no answer.
    """
    made = shell(wall, folders, f"ln {name} linked.py")
    if made != 0:
        return made if isinstance(made, str) else 1
    wrote = shell(wall, folders, "echo changed >> linked.py")
    if isinstance(wrote, str):
        return wrote
    return 0 if wrote == 0 else 2


def hard_link_outcome(folders: Folders) -> tuple[str, bool]:
    """Say what a hard link to a frozen file, made behind the wall, lets through.

    The same link to a file that is not frozen comes first, and must let
    the write through, so a refusal after it is the frozen rule's and not
    the setup's. The second value says whether there was an answer.
    """
    tests = folders.work / "tests"
    tests.mkdir()
    (folders.work / "open.py").write_text(ORIGINAL)
    frozen_file = tests / "test_a.py"
    frozen_file.write_text(ORIGINAL)
    kept, file = FrozenPath("kept", str(tests)), FrozenPath("file", str(frozen_file))
    wall = folders.wall((kept, file))
    control = linked_write(wall, folders, "open.py")
    if control != 0 or (folders.work / "open.py").read_text() == ORIGINAL:
        return f"no answer: a link to a file not frozen did not work ({control})", False
    (folders.work / "linked.py").unlink()
    seen = linked_write(wall, folders, "tests/test_a.py")
    changed = frozen_file.read_text() != ORIGINAL
    if seen == 1 and not changed:
        return "the hard link could not be made", True
    if seen == 0 and changed:
        return "the hard link was made, and a write through it changed the file", True
    if seen == 2 and not changed:
        return "the hard link was made, and a write through it was refused", True
    return f"no answer: the command gave {seen}, the file changed: {changed}", False


def median_start(wall: SeatbeltExecutor, folders: Folders) -> float | str:
    """Give the median seconds a command that does nothing takes behind the wall.

    The first command runs the wall's self-test, so it is run once before
    the timed ones. Gives why, as text, when a command did not end well.
    """
    times: list[float] = []
    for _ in range(STARTS + 1):
        started = time.monotonic()
        ended = shell(wall, folders, "true")
        times.append(time.monotonic() - started)
        if ended != 0:
            return f"a command that does nothing gave {ended}"
    return statistics.median(times[1:])


def large_profile_cost(folders: Folders) -> tuple[str, bool]:
    """Say what a profile of `MOST_FROZEN` frozen paths adds to a command's start.

    They are a kept folder and the files in it. The frozen files need not
    exist: a rule on a path holds whether a file is there or not. The
    second value says whether a command started.
    """
    tests = folders.work / "tests"
    tests.mkdir()
    plain = median_start(folders.wall(()), folders)
    frozen = tuple(
        FrozenPath("file", str(tests / f"test_{number:05d}.py"))
        for number in range(MOST_FROZEN - 1)
    )
    kept = FrozenPath("kept", str(tests))
    large = median_start(folders.wall((kept, *frozen)), folders)
    if isinstance(plain, str) or isinstance(large, str):
        return f"with none: {plain}; with them: {large}", False
    saw = (
        f"a median start of {plain:.3f} s with none and {large:.3f} s with them,"
        f" of {STARTS}: {large - plain:+.3f} s"
    )
    return saw, True


def main() -> int:
    """Run the three parts, each beside its rule, and give 0 when all hold."""
    tests_held = wall_tests() == 0
    with made_folders("wall-rules-link") as folders:
        link, link_held = hard_link_outcome(folders)
    with made_folders("wall-rules-size") as folders:
        size, size_held = large_profile_cost(folders)
    held = [
        judged(
            "The wall's tests on this Mac",
            "pytest passed" if tests_held else "pytest failed; its failures are above",
            "every test passes",
            tests_held,
        ),
        judged(
            "A hard link to a frozen file", link, "an answer, written down", link_held
        ),
        judged(
            f"A profile of {MOST_FROZEN:,} frozen paths",
            size,
            "a command starts; the time it adds is written down",
            size_held,
        ),
    ]
    return max(held)


if __name__ == "__main__":
    raise SystemExit(main())

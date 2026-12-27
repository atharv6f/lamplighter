"""The queue's command line: `uv run python -m scripts.mac_checks <command>`."""

import argparse
import fcntl
import os
import re
import signal
import sys
import time
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import NoReturn, cast

from scripts.mac_checks.check_commit import check_commit
from scripts.mac_checks.checks import CHECKS, PLACES, Place
from scripts.mac_checks.code_copy import (
    GitRefused,
    UnknownCommit,
    fetch,
    holds_file,
    require_on_a_branch,
)
from scripts.mac_checks.one_command import STOPS, Clocks, Ended
from scripts.mac_checks.waiting_line import Request, WaitingLine

# Everything the queue keeps: its clone, its copies, its requests and what
# each check printed.
HOME = Path.home() / "lamplighter-mac-checks"
CLONE = HOME / "repo"


def line_of(place: Place) -> WaitingLine:
    """Give the line of the commits to check in the place."""
    return WaitingLine(HOME / "requests" / place)


def add(
    commit: str, checks: Sequence[str], asked_by: str, screen_tests: Sequence[str]
) -> int:
    """Put a commit in the line, once GitHub has it on a branch."""
    # One at a time: git refuses two fetches at once, and each needs a number
    # of its own.
    with (HOME / "add.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            fetch(CLONE)
            require_on_a_branch(CLONE, commit)
            missing = _missing(commit, screen_tests)
        except UnknownCommit:
            print(f"No branch on GitHub holds the commit {commit}.", file=sys.stderr)
            print("Push it first, and give its whole id.", file=sys.stderr)
            return 1
        except GitRefused as refused:
            print(refused, file=sys.stderr)
            return 1
        if missing:
            print(f"That commit has no {' '.join(missing)}.", file=sys.stderr)
            return 1
        for place in PLACES:
            # Each check once, however often it was named.
            here = [name for name in CHECKS if name in checks]
            here = [name for name in here if CHECKS[name].place == place]
            if here:
                only = screen_tests if "screens" in here else ()
                request = line_of(place).add(commit, here, asked_by, only)
                print(f"{described(place, request)}: waits")
    return 0


def _missing(commit: str, screen_tests: Sequence[str]) -> list[str]:
    """Give the named classes the commit does not have, each in a file of its name.

    So a mistyped name is refused here, and never comes back as a pass of nothing.
    """
    return [
        name
        for name in screen_tests
        if not re.fullmatch("[A-Za-z]+UITests", name)
        or not holds_file(CLONE, commit, f"mac/UITests/{name}.swift")
    ]


def run(place: Place) -> int:
    """Check the commits that wait for the place in turn, until none waits.

    Started once for each commit added: while another run goes on, it takes
    the new commit too, so this one has nothing to do. Two Swift builds at
    once took more than twice as long as one on an M5 Pro, and left little
    memory for the model on this Mac.
    """
    while True:
        with _the_one_run(place) as held:
            if not held:
                print("A run is going on, and takes what waits.")
                return 0
            _check_all(place)
        # One added after the last look, while the lock was still held, has
        # no run of its own.
        if not line_of(place).waiting():
            return 0


@contextmanager
def _the_one_run(place: Place) -> Generator[bool]:
    """Hold the place for one run, or say that another holds it.

    The lock belongs to the open file, so macOS lets go of it when the run
    that holds it ends, however it ends.
    """
    with (HOME / f"{place}.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        with _going_file(place).open("w") as going:
            # Waits out a `show` that is looking, which takes no time.
            fcntl.flock(going, fcntl.LOCK_EX)
            yield True


def _is_going_on(place: Place) -> bool:
    """Say whether a run holds the place, and never stand in the way of one.

    A look has to take a lock itself. Were it the runs' own lock, a run that
    starts at that moment would take the look for another run, and leave.
    """
    with _going_file(place).open("w") as going:
        try:
            # Shared, so two looks do not take each other for a run.
            fcntl.flock(going, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def _going_file(place: Place) -> Path:
    return HOME / f"{place}.going"


def _check_all(place: Place) -> None:
    line = line_of(place)
    copy = HOME / f"copy-{place}"
    line.put_back()
    while request := line.take():
        print(f"{described(place, request)}: started", flush=True)
        output = output_folder(place, request)
        clocks = Clocks(wall=time.time, awake=time.monotonic)
        result = check_commit(request, CLONE, copy, output, os.environ, clocks)
        line.finish(request, result)
        print(found(place, request, result), flush=True)


def show(place: Place) -> int:
    """Print what the place is checking, what waits, and the newest results."""
    line = line_of(place)
    state = "running" if _is_going_on(place) else "stopped, and waits for a run"
    for request in line.running():
        print(f"{described(place, request)}: {state}")
    for request in line.waiting():
        print(f"{described(place, request)}: waits")
    for request, result in line.done()[-10:]:
        print(found(place, request, result))
    return 0


def output_folder(place: Place, request: Request) -> Path:
    """Give the folder that keeps what the request's checks printed and drew."""
    return HOME / "output" / place / str(request.number)


def described(place: Place, request: Request) -> str:
    """Give the request in one line."""
    checks = " ".join(request.checks)
    # Said with each result, so a pass of a few is never read as one of all.
    only = f" (only {' '.join(request.screen_tests)})" * bool(request.screen_tests)
    asked = f"{checks}{only}  for {request.asked_by}"
    return f"{place} {request.number}  {request.commit[:12]}  {asked}"


def found(place: Place, request: Request, result: Mapping[str, Ended]) -> str:
    """Give how each check of the request ended, and where its output is."""
    lines = [f"{described(place, request)}: {output_folder(place, request)}"]
    for name, ended in result.items():
        slept = f", the Mac slept {ended.slept_seconds} s" * bool(ended.slept_seconds)
        lines.append(f"    {name}: {ended.outcome}, {ended.seconds} s{slept}")
    return "\n".join(lines)


def _stopped(_signal: int, _frame: object) -> NoReturn:
    # An exit, unlike the signal's own end, stops the check that is running
    # and everything it started.
    sys.exit(1)


def main(arguments: Sequence[str]) -> int:
    """Read the command line and do what it asks."""
    parser = argparse.ArgumentParser(prog="scripts.mac_checks")
    commands = parser.add_subparsers(dest="command", required=True)
    adding = commands.add_parser("add", help="put a commit in the line")
    adding.add_argument("commit", help="a commit on a branch on GitHub")
    adding.add_argument("checks", nargs="+", choices=CHECKS)
    adding.add_argument("--asked-by", required=True, help="who gets the result")
    adding.add_argument(
        "--screen-tests",
        nargs="+",
        default=[],
        metavar="CLASS",
        help="the classes `screens` runs, instead of all",
    )
    running = commands.add_parser("run", help="check what waits, until nothing does")
    showing = commands.add_parser("show", help="print the line and the newest results")
    for command in (running, showing):
        command.add_argument("place", choices=PLACES)
    asked = parser.parse_args(arguments)
    if asked.command == "add":
        if asked.screen_tests and "screens" not in asked.checks:
            parser.error("--screen-tests goes with the check `screens`")
        return add(
            asked.commit,
            cast("list[str]", asked.checks),
            asked.asked_by,
            cast("list[str]", asked.screen_tests),
        )
    place = cast("Place", asked.place)
    if asked.command == "show":
        return show(place)
    for stop in STOPS:
        # One that `nohup` set to be ignored stays so.
        if signal.getsignal(stop) != signal.SIG_IGN:
            signal.signal(stop, _stopped)
    return run(place)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

"""The queue's command line: `uv run python -m scripts.mac_checks <command>`."""

import argparse
import fcntl
import os
import signal
import sys
import time
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import NoReturn, cast

from scripts.mac_checks.check_commit import check_commit
from scripts.mac_checks.checks import CHECKS
from scripts.mac_checks.code_copy import (
    GitRefused,
    UnknownCommit,
    fetch,
    require_on_a_branch,
)
from scripts.mac_checks.one_command import STOPS, Clocks, Ended
from scripts.mac_checks.waiting_line import Request, WaitingLine

# Everything the queue keeps: its clone, its copy, its requests and what
# each check printed.
HOME = Path.home() / "lamplighter-mac-checks"
CLONE = HOME / "repo"
# One commit is checked at a time. Two Swift builds at once took more than
# twice as long as one on an M5 Pro, and left little memory for the model on
# this Mac.
COPY = HOME / "copy"


def add(line: WaitingLine, commit: str, checks: Sequence[str], asked_by: str) -> int:
    """Put a commit in the line, once GitHub has it on a branch."""
    # One at a time: git refuses two fetches at once, and each needs a number
    # of its own.
    with (HOME / "add.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            fetch(CLONE)
            require_on_a_branch(CLONE, commit)
        except UnknownCommit:
            print(f"No branch on GitHub holds the commit {commit}.", file=sys.stderr)
            print("Push it first, and give its whole id.", file=sys.stderr)
            return 1
        except GitRefused as refused:
            print(refused, file=sys.stderr)
            return 1
        # Each check once, however often it was named.
        request = line.add(commit, tuple(dict.fromkeys(checks)), asked_by)
    print(f"{described(request)}: waits")
    return 0


def run(line: WaitingLine) -> int:
    """Check waiting commits one after another, until none waits.

    Started once for each commit added: while another run goes on, it takes
    the new commit too, so this one has nothing to do.
    """
    while True:
        with _the_one_run() as held:
            if not held:
                print("A run is going on, and takes what waits.")
                return 0
            _check_all(line)
        # One added after the last look, while the lock was still held, has
        # no run of its own.
        if not line.waiting():
            return 0


@contextmanager
def _the_one_run() -> Generator[bool]:
    """Hold the place of the one run, or say that another holds it.

    The lock belongs to the open file, so macOS lets go of it when the run
    that holds it ends, however it ends.
    """
    with (HOME / "run.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True


def _check_all(line: WaitingLine) -> None:
    line.put_back()
    while request := line.take():
        print(f"{described(request)}: started", flush=True)
        output = output_folder(request)
        clocks = Clocks(wall=time.time, awake=time.monotonic)
        result = check_commit(request, CLONE, COPY, output, os.environ, clocks)
        line.finish(request, result)
        print(found(request, result), flush=True)


def show(line: WaitingLine) -> int:
    """Print what is being checked, what waits, and the newest results."""
    with _the_one_run() as held:
        state = "stopped, and waits for a run" if held else "running"
    for request in line.running():
        print(f"{described(request)}: {state}")
    for request in line.waiting():
        print(f"{described(request)}: waits")
    for request, result in line.done()[-10:]:
        print(found(request, result))
    return 0


def output_folder(request: Request) -> Path:
    """Give the folder that keeps what the request's checks printed and drew."""
    return HOME / "output" / str(request.number)


def described(request: Request) -> str:
    """Give the request in one line."""
    checks = " ".join(request.checks)
    return f"{request.number}  {request.commit[:12]}  {checks}  for {request.asked_by}"


def found(request: Request, result: Mapping[str, Ended]) -> str:
    """Give how each check of the request ended, and where its output is."""
    lines = [f"{described(request)}: {output_folder(request)}"]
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
    commands.add_parser("run", help="check what waits, until nothing does")
    commands.add_parser("show", help="print the line and the newest results")
    asked = parser.parse_args(arguments)
    line = WaitingLine(HOME / "requests")
    if asked.command == "add":
        checks = cast("list[str]", asked.checks)
        return add(line, asked.commit, checks, asked.asked_by)
    if asked.command == "run":
        for stop in STOPS:
            # One that `nohup` set to be ignored stays so.
            if signal.getsignal(stop) != signal.SIG_IGN:
                signal.signal(stop, _stopped)
        return run(line)
    return show(line)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

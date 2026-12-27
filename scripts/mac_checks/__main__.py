"""The queue's command line: `uv run python -m scripts.mac_checks <command>`."""

import argparse
import os
import signal
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import NoReturn, cast

from scripts.mac_checks.check_commit import check_commit
from scripts.mac_checks.checks import CHECKS
from scripts.mac_checks.code_copy import UnknownCommit, commit_on_a_branch, fetch
from scripts.mac_checks.held_copy import held_copy
from scripts.mac_checks.one_command import Clocks, Ended
from scripts.mac_checks.waiting_line import Request, WaitingLine

# Everything the queue keeps: its clone, its copies, its requests and what
# each check printed.
HOME = Path.home() / "lamplighter-mac-checks"
CLONE = HOME / "repo"
# One commit is checked in each copy at a time. Two, since the model on this
# Mac holds about half of its memory.
COPIES = (HOME / "copy-1", HOME / "copy-2")


def add(line: WaitingLine, commit: str, checks: Sequence[str], asked_by: str) -> int:
    """Put a commit in the line, once GitHub has it on a branch."""
    fetch(CLONE)
    try:
        whole = commit_on_a_branch(CLONE, commit)
    except UnknownCommit:
        print(f"No branch on GitHub holds {commit}. Push it first.", file=sys.stderr)
        return 1
    # Each check once, however often it was named.
    request = line.add(whole, tuple(dict.fromkeys(checks)), asked_by)
    print(f"{described(request)}: waits")
    return 0


def run(line: WaitingLine) -> int:
    """Check waiting commits one after another in a free copy, until none waits.

    Started once for each commit added: when every copy is held, the runs
    that hold them take the new commit too, so this one has nothing to do.
    """
    while True:
        with held_copy(COPIES) as copy:
            if copy is None:
                print("Every copy is in use. A run going on takes what waits.")
                return 0
            line.put_back(copy.name)
            while request := line.take(copy.name):
                print(f"{described(request)}: started in {copy.name}", flush=True)
                result = check_commit(
                    request,
                    CLONE,
                    copy,
                    output_folder(request),
                    os.environ,
                    Clocks(wall=time.time, awake=time.monotonic),
                )
                line.finish(copy.name, request, result)
                print(found(request, result), flush=True)
        # One added after the last look, while the copy was still held, has
        # no run of its own.
        if not line.waiting():
            return 0


def show(line: WaitingLine) -> int:
    """Print what is being checked, what waits, and the newest results."""
    for request in line.running():
        print(f"{described(request)}: running")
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
        signal.signal(signal.SIGTERM, _stopped)
        signal.signal(signal.SIGHUP, _stopped)
        return run(line)
    return show(line)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

"""The command line: `uv run python -m scripts.trial <session> [--seed N]`.

It prints the seed first, as every random choice of a session comes from
it, then runs the session and writes its report.
"""

import argparse
import os
import secrets
import sys
from datetime import UTC, datetime
from pathlib import Path

from lamplighter.app.config import load_config
from scripts.trial.clocks import read_clocks
from scripts.trial.macos import run_command
from scripts.trial.report import open_report
from scripts.trial.sessions.check import Checked, Mac, run_checks

CLONE = Path(__file__).resolve().parents[2]
SESSIONS = ("check", "uninstall")


def main(arguments: list[str]) -> int:
    """Run the session named, and give its exit status: 0 when it passed."""
    parser = argparse.ArgumentParser(prog="python -m scripts.trial")
    parser.add_argument("session", choices=SESSIONS)
    parser.add_argument("--seed", type=int, default=secrets.randbelow(2**32))
    args = parser.parse_args(arguments)
    print(f"seed {args.seed}")
    if args.session == "uninstall":
        return uninstall()
    return check()


def uninstall() -> int:
    """Remove the trial's agent, as `service uninstall` on its settings does."""
    settings = str(CLONE / "trial.toml")
    line = ["lamplighter", "--config", settings, "service", "uninstall"]
    ran = run_command(line, 120.0)
    print(ran.output, end="")
    return 1 if ran.status is None else ran.status


def check() -> int:
    """Run every check, write each to the report, and print the ones that failed."""
    store = Path(load_config(CLONE / "trial.toml").store.dir)
    mac = Mac(run_command, os.getuid(), CLONE, store, _alive, read_clocks)
    results = run_checks(mac)
    report = open_report(store, "check", datetime.now(UTC))
    try:
        for each in results:
            report.add(
                {"check": each.name, "passed": each.fix is None, "found": each.found}
            )
    finally:
        report.close()
    for each in results:
        print(_line(each))
    print(f"report: {report.path}")
    return 0 if all(each.fix is None for each in results) else 1


def _line(checked: Checked) -> str:
    if checked.fix is None:
        return f"pass  {checked.name}: {checked.found}"
    return f"FAIL  {checked.name}: {checked.found}. To fix: {checked.fix}"


def _alive(pid: int) -> bool:
    # As `kill -0`: the signal is only checked, never sent.
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

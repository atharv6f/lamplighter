"""The command line: `uv run python -m scripts.trial <session>`."""

import argparse
import os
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
    args = parser.parse_args(arguments)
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
    """Run every check, writing and printing each as it ends: 0 when all pass."""
    store = Path(load_config(CLONE / "trial.toml").store.dir)
    mac = Mac(run_command, os.getuid(), CLONE, store, _alive, read_clocks)
    report = open_report(store, "check", datetime.now(UTC))
    print(f"report: {report.path}")
    passed = True
    try:
        for each in run_checks(mac):
            report.add(
                {"check": each.name, "passed": each.fix is None, "found": each.found}
            )
            print(_line(each), flush=True)
            passed = passed and each.fix is None
    finally:
        report.close()
    return 0 if passed else 1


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

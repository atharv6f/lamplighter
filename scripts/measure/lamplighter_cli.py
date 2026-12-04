"""Runs the `lamplighter` command on a measurement's settings, as you would type it."""

import subprocess
import sys
from pathlib import Path

from scripts.measure.own_settings import REPO_ROOT

# The command this checkout's environment installed, beside its Python.
COMMAND = Path(sys.executable).parent / "lamplighter"


def command_line(settings: Path, *words: str) -> list[str]:
    """Give the command line of `lamplighter <words>` on the settings file."""
    return [str(COMMAND), "--config", str(settings), *words]


def lamplighter(
    settings: Path, *words: str, typed: str = ""
) -> subprocess.CompletedProcess[str]:
    """Run `lamplighter <words>` to its end, with `typed` as what you type.

    Its output and errors are printed too, so the record shows them.
    """
    ran = subprocess.run(
        command_line(settings, *words),
        cwd=REPO_ROOT,
        input=typed,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    print(f"$ lamplighter {' '.join(words)}  (exit {ran.returncode})")
    print(ran.stdout + ran.stderr)
    return ran

"""Runs one of the screen's own scripts with the screen env's Python."""

import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path

# Gives the exit code and the standard output of a Python run on a script
# with these words, under only this environment.
type RunPython = Callable[[Path, Path, list[str], Mapping[str, str]], tuple[int, str]]


def run_python(
    python: Path, script: Path, words: list[str], environment: Mapping[str, str]
) -> tuple[int, str]:
    """Run the script with `python`, and give its exit code and what it printed.

    `env -i` gives the script no variable but the ones named, and `-I`
    keeps Python from reading any of its own from the environment or the
    user's folder. Its errors go to this process's, so a download's
    progress is seen as it goes. It is given the descriptors this process
    marks inheritable, which is only the screen's lock while a screen
    command holds it.
    """
    variables = [f"{name}={value}" for name, value in environment.items()]
    found = subprocess.run(
        ["/usr/bin/env", "-i", *variables, str(python), "-I", str(script), *words],
        stdout=subprocess.PIPE,
        text=True,
        check=False,
        close_fds=False,
    )
    return found.returncode, found.stdout

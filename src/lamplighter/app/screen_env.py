"""Makes the screen's Python, the env its trainer and servers run in, from the lock."""

import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path

# Gives the exit code of `uv` run with these arguments and only this
# environment.
type RunUv = Callable[[list[str], Mapping[str, str]], int]


def make_env(project: Path, env: Path, home: str, path: str, run_uv: RunUv) -> int:
    """Install the lock's versions of `project` into the folder `env`.

    `--locked` installs the lock's versions only, and refuses a lock that
    no longer matches its `pyproject.toml`, so the env is always one the
    lock names. uv is given only the home folder, the search path, and
    where to put the env, so no variable of the shell picks its Python or
    its packages.
    """
    arguments = ["sync", "--locked", "--project", str(project)]
    return run_uv(
        arguments, {"HOME": home, "PATH": path, "UV_PROJECT_ENVIRONMENT": str(env)}
    )


def run_uv(arguments: list[str], environment: Mapping[str, str]) -> int:
    """Run `uv` with the arguments and environment given, and give its exit code."""
    return subprocess.run(["uv", *arguments], env=environment, check=False).returncode

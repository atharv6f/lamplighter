"""Says whether a pull request changes a file the simulation must test.

GitHub's `simulation` job runs it first:

    uv run --no-project python scripts/service_paths_changed.py <event> <base branch>

It prints `changed=yes` or `changed=no` to the file named by
`GITHUB_OUTPUT`, and to the terminal. A scheduled run always gets `yes`.
A pull request gets `yes` when `git diff` against its base names a file
under one of the paths below. With `no`, the job has nothing more to do
and passes, so a required check is never left waiting.
"""

import os
import subprocess
import sys
from collections.abc import Iterable

# All of the product and all of the tests, since the simulation is built
# from shared test kits as well as its own files, and the settings that
# pick the versions it runs on. A change to docs alone skips it.
SERVICE_PATHS = (
    "src/",
    "tests/",
    "scripts/service_paths_changed.py",
    "pyproject.toml",
    "uv.lock",
    ".github/workflows/simulation.yml",
)


def touches_service(names: Iterable[str]) -> bool:
    """Say whether any of the changed files is under a service path."""
    return any(name.startswith(SERVICE_PATHS) for name in names)


def changed_files(base: str) -> list[str]:
    """Give the files this branch changes since it left `base`."""
    found = subprocess.run(
        ["git", "diff", "--name-only", f"origin/{base}...HEAD"],
        capture_output=True,
        text=True,
        check=True,
    )
    return found.stdout.split()


def main(arguments: list[str]) -> int:
    """Print whether the simulation must run, for the event and base given."""
    event, base = arguments
    changed = event == "schedule" or touches_service(changed_files(base))
    line = f"changed={'yes' if changed else 'no'}"
    print(line if changed else f"{line}\nNo service path changed.")
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as file:
            file.write(line + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

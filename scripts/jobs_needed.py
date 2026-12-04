"""Says which of CI's jobs a run needs, from the files a pull request changes.

GitHub's `changes` job runs it first:

    uv run --no-project python scripts/jobs_needed.py <event>

It prints one line for each job below, `<job>=yes` or `<job>=no`, to the
file named by `GITHUB_OUTPUT` and to the terminal. The workflow skips a
job only on a `no`.

A pull request needs a job when a file it changes can change what the job
finds. The files are those changed since the branch left `main`, whatever
branch the pull request is opened against, so the top of a stack of pull
requests runs every job any of the stack needs. Any other event, such as
a push to `main`, gets `yes` for every job.

Each rule names the files known to leave a job alone. A file no rule
knows makes the job run, so a wrong guess costs time and never hides a
failure.
"""

import os
import subprocess
import sys
from collections.abc import Iterable

# The folders that hold only tasks: what Harbor builds, runs and checks.
TASKS = ("bench/tasks/", "bench/tiers/")
# The code `bench check` runs to make a job of each task, start Harbor and
# read what it left. The rest of `src/` reaches the task check only through
# what every task shares, which `bench-easy` proves on the easy tier.
BENCH_CODE = (
    "src/lamplighter/bench/",
    "src/lamplighter/adapters/harbor_jobs/",
    "src/lamplighter/app/bench_",
    "src/lamplighter/app/task_",
)


def is_doc(name: str) -> bool:
    """Say whether the file is a page for people: under `docs/`, or `.md` at the root.

    A `.md` file deeper down may be a task's instruction or a test's
    input, so it is not counted as one.
    """
    return name.startswith("docs/") or ("/" not in name and name.endswith(".md"))


def leaves_tasks_alone(name: str) -> bool:
    """Say whether a change to the file cannot change the check of one task alone.

    `pyproject.toml` is here because a pin changed in it changes `uv.lock`
    too, which is not.
    """
    if name.startswith("src/"):
        return not name.startswith(BENCH_CODE)
    return is_doc(name) or name.startswith("tests/") or name == "pyproject.toml"


def jobs_needed(names: Iterable[str]) -> dict[str, bool]:
    """Give, for each job a pull request can skip, whether these changes need it.

    `wall` and `containers` run the product, so any file but a doc needs
    them. `simulation` runs it too, and reads no task. `bench` checks
    every task, which only a change to a task or to the bench can break.
    """
    changed = [name for name in names if not is_doc(name)]
    return {
        "wall": bool(changed),
        "containers": bool(changed),
        "simulation": any(not name.startswith(TASKS) for name in changed),
        "bench": any(not leaves_tasks_alone(name) for name in changed),
    }


def changed_files() -> list[str]:
    """Give the files this branch changes since it left `main`.

    A moved file is given under both names: the folder it left may need a
    job that the folder it went to does not.
    """
    found = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", "-z", "origin/main...HEAD"],
        capture_output=True,
        text=True,
        check=True,
    )
    return [name for name in found.stdout.split("\0") if name]


def main(arguments: list[str]) -> int:
    """Print which jobs the run needs, for the event given."""
    (event,) = arguments
    if event == "pull_request":
        needed = jobs_needed(changed_files())
    else:
        needed = dict.fromkeys(jobs_needed([]), True)
    lines = "".join(f"{job}={'yes' if run else 'no'}\n" for job, run in needed.items())
    print(lines, end="")
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as file:
            file.write(lines)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

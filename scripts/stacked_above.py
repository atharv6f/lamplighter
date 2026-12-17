"""Finds the open pull requests stacked on this one, whose runs check it too.

GitHub's `changes` job runs it on the first run of a pull request's commit:

    uv run --no-project python scripts/stacked_above.py <repository> <branch> <commit>

A pull request is stacked on this one when it is open and its base is this
one's head branch. It holds every commit of this one, and its run is judged
by all it changes since `main`, so that run tests this one's code with this
one's tests. This one then needs no job of its own, and a stack costs one
run for each push to its top, not one for each pull request under it.

It prints `above=#12 #15`, or `above=` when none is stacked on this one, to
the file named by `GITHUB_OUTPUT` and to the terminal. Before it names any,
it marks this one's head commit with a status left pending, so GitHub never
shows a commit as passed that no job ran on. When GitHub gives no answer or
refuses the mark, it says so and prints `above=`: the pull request then
runs its own jobs, so a failure here costs time and never hides one.
"""

import json
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from urllib.parse import quote

# Asks GitHub's API through `gh api` with these arguments, and gives what it
# printed, or nothing if the call failed.
Ask = Callable[[Sequence[str]], str | None]

# The name of the status on the commit. checks.yml sets the same one to
# passed when the run is asked for again and checks the commit alone.
STATUS = "checked by"
WAITING = "The pull requests stacked on this one. Run this run again to check it alone."


def gh_api(arguments: Sequence[str]) -> str | None:
    """Give what `gh api` printed for the arguments, and say why if it failed."""
    done = subprocess.run(
        ["gh", "api", *arguments], capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        print(f"::warning::gh api {arguments[2]} failed: {done.stderr.strip()}")
        return None
    return done.stdout


def stacked_on(repository: str, branch: str, ask: Ask) -> list[int]:
    """Give the numbers of the open pull requests whose base is the branch.

    An empty list when GitHub gave no answer. The base of each is read
    again here, so an answer that listed every open pull request would not
    name them all.
    """
    answer = ask(
        ["-X", "GET", f"repos/{repository}/pulls"]
        + ["-f", "state=open", "-f", f"base={branch}", "-f", "per_page=100"]
    )
    if answer is None:
        return []
    return sorted(
        pull["number"] for pull in json.loads(answer) if pull["base"]["ref"] == branch
    )


def mark_checked_above(repository: str, branch: str, commit: str, ask: Ask) -> bool:
    """Leave a pending status on the commit that says where it is checked.

    Its link lists the pull requests stacked on the branch. False when
    GitHub refused the mark.
    """
    stacked = f"https://github.com/{repository}/pulls?q=" + quote(
        f"is:pr is:open base:{branch}"
    )
    answer = ask(
        ["-X", "POST", f"repos/{repository}/statuses/{commit}"]
        + ["-f", "state=pending", "-f", f"context={STATUS}"]
        + ["-f", f"description={WAITING}", "-f", f"target_url={stacked}"]
    )
    return answer is not None


def main(arguments: list[str], ask: Ask = gh_api) -> int:
    """Print the pull requests whose runs check this one, once its commit is marked."""
    repository, branch, commit = arguments
    above = stacked_on(repository, branch, ask)
    if above and not mark_checked_above(repository, branch, commit, ask):
        above = []
    names = " ".join(f"#{number}" for number in above)
    if above:
        print(f"::notice::No job runs here: the run of {names} checks this one too.")
    line = f"above={names}\n"
    print(line, end="")
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as file:
            file.write(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

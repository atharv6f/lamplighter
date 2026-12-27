"""Finds what else checks a pull request, so its own run need not.

GitHub's `changes` job runs it on the first run of a pull request's commit:

    uv run --no-project python scripts/checked_elsewhere.py \
        <repository> <base> <branch> <commit>

Two kinds of pull request are checked elsewhere:

- One into `next`. Its author ran the checks before they opened it and merges
  it at once, and the push to `next` runs every job. So its own run would only
  take machines from that one.
- One with another open pull request stacked on it, whose base is this one's
  head branch. The one above holds every commit of this one, and its run is
  judged by all the stack changes, so that run tests this one's code with this
  one's tests. A stack then costs one run for each push to its top, not one
  for each pull request under it. A pull request from `next`
  itself is never one of these: those into `next` hold work that it does not.

It prints `by=next`, `by=#12 #15`, or `by=` when nothing else checks this one,
to the file named by `GITHUB_OUTPUT` and to the terminal. Before it names any,
it marks this one's head commit with a status left pending, so GitHub never
shows a commit as passed that no job ran on. When GitHub gives no answer or
refuses the mark, it says so and prints `by=`: the pull request then runs its
own jobs, so a failure here costs time and never hides one.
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

# The branch that takes all new work. Its pushes run every job.
NEXT = "next"
# The name of the status on the commit. checks.yml sets the same one to
# passed when the run is asked for again and checks the commit alone.
STATUS = "checked by"
BY_NEXT = "Its author, then the run on next. Run this run again to check it here."
BY_STACK = (
    "The pull requests stacked on this one. Run this run again to check it alone."
)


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


def mark(repository: str, commit: str, says: str, where: str, ask: Ask) -> bool:
    """Leave a pending status on the commit that says where it is checked.

    `where` is the page its link opens, within the repository's own pages.
    False when GitHub refused the mark.
    """
    answer = ask(
        ["-X", "POST", f"repos/{repository}/statuses/{commit}"]
        + ["-f", "state=pending", "-f", f"context={STATUS}"]
        + ["-f", f"description={says}"]
        + ["-f", f"target_url=https://github.com/{repository}/{where}"]
    )
    return answer is not None


def checked_by(
    repository: str, base: str, branch: str, commit: str, ask: Ask
) -> list[str]:
    """Name what checks the commit instead of its own run, once it is marked."""
    if base == NEXT:
        where = "actions?query=" + quote(f"branch:{NEXT}")
        return [NEXT] if mark(repository, commit, BY_NEXT, where, ask) else []
    if branch == NEXT:
        return []
    above = stacked_on(repository, branch, ask)
    where = "pulls?q=" + quote(f"is:pr is:open base:{branch}")
    if above and mark(repository, commit, BY_STACK, where, ask):
        return [f"#{number}" for number in above]
    return []


def main(arguments: list[str], ask: Ask = gh_api) -> int:
    """Print what checks the pull request, so no job of its own need run."""
    repository, base, branch, commit = arguments
    names = " ".join(checked_by(repository, base, branch, commit, ask))
    if names:
        print(f"::notice::No job runs here: the run of {names} checks this one too.")
    line = f"by={names}\n"
    print(line, end="")
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as file:
            file.write(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

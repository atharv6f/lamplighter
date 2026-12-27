"""One of the queue's own copies of the code, put at a commit for each check.

The copies are worktrees of a clone only the queue uses, so no check reads
or changes the folder you work in, and two checks never share one.
"""

import subprocess
from pathlib import Path


class UnknownCommit(Exception):
    """The commit is on no branch of the repository on GitHub."""


def fetch(clone: Path) -> None:
    """Bring every branch of the repository into the clone."""
    _git(clone, "fetch", "--quiet", "--prune", "origin")


def commit_on_a_branch(clone: Path, name: str) -> str:
    """Give the whole id of a commit that a branch on GitHub holds.

    Only someone who may write to the repository can put a commit on one of
    its branches. A pull request from a stranger's fork is on none, so its
    code is never run here.
    """
    found = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", "--end-of-options"]
        + [f"{name}^{{commit}}"],
        cwd=clone,
        capture_output=True,
        text=True,
        check=False,
    )
    commit = found.stdout.strip()
    if not commit or not _git(clone, "branch", "--remotes", "--contains", commit):
        raise UnknownCommit(name)
    return commit


def put_at(clone: Path, copy: Path, commit: str) -> None:
    """Put the copy at the commit, with nothing an earlier check left.

    What earlier builds compiled goes too, so a pass never rests on it.
    """
    if not copy.exists():
        _git(clone, "worktree", "prune")
        _git(clone, "worktree", "add", "--quiet", "--detach", str(copy), commit)
    _git(copy, "checkout", "--quiet", "--force", "--detach", commit)
    _git(copy, "clean", "--quiet", "-ffdx")


def new_files(copy: Path, pattern: str) -> list[Path]:
    """Give the files matching the pattern that a check made and git does not know."""
    listed = _git(
        copy, "ls-files", "-z", "--others", "--exclude-standard", "--", pattern
    )
    return [copy / name for name in listed.split("\0") if name]


def _git(folder: Path, *arguments: str) -> str:
    done = subprocess.run(
        ["git", *arguments], cwd=folder, capture_output=True, text=True, check=True
    )
    return done.stdout

"""The queue's own copy of the code, made anew for each commit it checks.

It is made from a clone only the queue uses, so no check reads or changes the
folder you work in.
"""

import re
import shutil
import subprocess
from pathlib import Path


class GitRefused(Exception):
    """Git would not do what the queue asked, with what git said."""


class UnknownCommit(Exception):
    """The name is no whole commit id that a branch on GitHub holds."""


def fetch(clone: Path) -> None:
    """Bring every branch of the repository into the clone."""
    _git(clone, "fetch", "--quiet", "--prune", "origin")


def require_on_a_branch(clone: Path, commit: str) -> None:
    """Refuse a commit that no branch of the repository on GitHub holds.

    Only someone who may write to the repository can put a commit on one of
    its branches. A pull request from a stranger's fork is on none, so its
    code is never run here. A branch's name is refused too: in this clone it
    may stand for an older commit than on GitHub.
    """
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise UnknownCommit(commit)
    try:
        branches = _git(clone, "branch", "--remotes", "--contains", commit)
    except GitRefused as refused:
        raise UnknownCommit(commit) from refused
    if not branches:
        raise UnknownCommit(commit)


def branch_point(clone: Path, commit: str) -> str:
    """Give the commit of `next` that the commit's branch last held."""
    return _git(clone, "merge-base", commit, "origin/next").strip()


def changed_files(clone: Path, before: str, after: str, pattern: str) -> list[str]:
    """Give the files matching the pattern that differ between two commits."""
    listed = _git(clone, "diff", "--name-only", "-z", before, after, "--", pattern)
    return [name for name in listed.split("\0") if name]


def holds_file(clone: Path, commit: str, name: str) -> bool:
    """Say whether the commit has a file of this name, by its whole path."""
    return bool(_git(clone, "ls-tree", "--name-only", commit, "--", name))


def make_copy(clone: Path, copy: Path, commit: str) -> None:
    """Make the copy again from nothing, at the commit.

    Nothing an earlier commit left is in it, so no pass rests on that, and
    neither is a lock of git's that a stopped run left behind.
    """
    if copy.exists():
        shutil.rmtree(copy)
    _git(clone, "clone", "--quiet", "--shared", "--no-checkout", ".", str(copy))
    _git(copy, "checkout", "--quiet", "--detach", commit)


def new_files(copy: Path, pattern: str) -> list[Path]:
    """Give the files matching the pattern that a check made and git does not know."""
    listed = _git(
        copy, "ls-files", "-z", "--others", "--exclude-standard", "--", pattern
    )
    return [copy / name for name in listed.split("\0") if name]


def _git(folder: Path, *arguments: str) -> str:
    done = subprocess.run(
        ["git", *arguments], cwd=folder, capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise GitRefused(f"git {arguments[0]}: {done.stderr.strip()}")
    return done.stdout

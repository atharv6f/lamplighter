"""The port that fetches a pull request into the stage, reads branches and pushes."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.failure import Failure

# A name with some letter, then an address with an @ and no space, as git
# writes them in a commit. Neither has a control character, which git
# could not take in its environment. The code settings ask for more.
_NAME = r"[^<>\x00-\x1f\x7f]*[^<>\s][^<>\x00-\x1f\x7f]*"
_ADDRESS = r"[^<>\s\x00-\x1f\x7f]+@[^<>\s\x00-\x1f\x7f]+"
_AUTHOR = re.compile(f"({_NAME}) <({_ADDRESS})>")


@dataclass(frozen=True, slots=True)
class PullHeads:
    """A pull request's head and base, as fetched into the stage.

    `head` is the pull request's head commit, and `base` the tip of
    `base_branch`. `merge_base` is where the two parted, so the change to
    review is from it to `head`. `head_is_own` says a branch of the
    repository itself has `head` as its tip: someone who can write to
    your repository put that commit there. A fork's head is own only
    when one of your branches has that same commit as its tip.
    """

    head: str
    base_branch: str
    base: str
    merge_base: str
    head_is_own: bool


@dataclass(frozen=True, slots=True)
class NotOnRemote:
    """The commits a base holds that no branch of the remote has.

    `count` is how many, and `subject` and `author` are the newest one's
    first line and author's name, as its commit gives them.
    """

    count: int
    subject: str
    author: str


@dataclass(frozen=True, slots=True)
class PartSave:
    """What a save of several repositories' copy holds of one of them.

    `base` is the commit of the repository the copy started from, and
    `commit` one commit on it with the files of the repository's folder.
    Both are in the repository's own stage, so it can be pushed from there.
    """

    base: str
    commit: str


def author_parts(author: str) -> tuple[str, str] | None:
    """Give the name and address of `Name <address>`, or None when it is not that."""
    found = _AUTHOR.fullmatch(author)
    return None if found is None else (found[1], found[2])


class RepoRemote(Protocol):
    """Fetches a pull request into the stage, reads branches, pushes one commit.

    Callers can rely on this:

    - Your checkout is never read or written by any method.
    - `fetch_pull` writes only the workspace's refs under
      `refs/lamplighter/` and objects in the stage. A fetched tree is
      never checked out by this port.
    - `fetch_pull` and `fetch_branches` hold the stage's lock while
      they write it, and make the stage when it is missing.
    - `fetch_branches` writes only `refs/lamplighter/heads/*`,
      `refs/lamplighter/default` and objects in the stage: a cache of the
      remote's branches, and of the commit its default branch is at.
    - `fetch_for_copy` does what `fetch_branches` does, and gives the
      commit a new copy starts from: the one the default branch is at. For
      a name that joins several repositories it does it for each, and then
      leaves one commit in the stage of the joined name, with each
      repository's files in its folder of `folders_of`. The same commits of
      the repositories make the same commit on every call.
    - `part_save` takes a joined name and a save of a copy of it, and
      gives what the save holds of one repository, or None when that
      repository's folder is as the copy started. The same save gives the
      same commit on every call. It writes only objects, in that
      repository's stage.
    - `branches` reads the remote's branch tips and writes nothing.
    - `not_on_remote` reads the stage alone. It counts the commits of a
      base that no branch in the cache `fetch_branches` last wrote has,
      so a commit that only another remote of your source has counts.
    - `push_commit` reads the stage alone, and gives the id of the commit
      `commit_for_push` makes from the same snapshot, message and author,
      so a plan can hold the commit it will push.
    - `commit_for_push` writes, under the stage's lock, one commit and
      the ref `refs/lamplighter/push/<workspace id>` to it, and nothing
      else. The commit has the snapshot's tree, the snapshot's one
      parent, and its commit date in UTC as both dates, and its message
      ends with a newline, so the same arguments give the same commit on
      every call.
    - `push` pushes exactly the commit given, a full commit id the stage
      holds, to the branch `lamplighter/<workspace id>`, and nothing
      else. It replaces that branch even when the new commit does not
      come after the old one, as a forced push does.
    - The sign-in reaches git only through the harness's credential
      helper, on a pipe git inherits, and never in an argument, the
      environment or a file. The helper gives it for `https` to
      `github.com` alone.
    - No method raises for an expected failure: `needs_user` when the
      sign-in is missing or refused, `invalid_input` for a repository
      with no remote, or a pull request, branch or commit that is not
      there, `denied` when the remote refuses a push it was sent, as a
      rule of the repository does, and `unavailable` for the network. A
      push that may have reached the remote says so in its effect.
    """

    async def fetch_pull(
        self, repo: str, number: int, base_branch: str, workspace_id: str
    ) -> PullHeads | Failure:
        """Fetch pull request `number` and `base_branch` for this workspace."""
        ...

    async def fetch_branches(self, repo: str) -> Mapping[str, str] | Failure:
        """Fetch the remote's branches into the stage's cache, by name."""
        ...

    async def fetch_for_copy(self, name: str) -> str | Failure:
        """Fetch what a new copy starts from, and give its commit."""
        ...

    async def part_save(
        self, name: str, repo: str, base: str, snapshot: str
    ) -> PartSave | None | Failure:
        """Give what `snapshot`, of a copy made at `base`, holds of `repo`."""
        ...

    async def branches(self, repo: str) -> Mapping[str, str] | Failure:
        """Give the remote's branch tips, by name, writing nothing."""
        ...

    async def not_on_remote(self, repo: str, base: str) -> NotOnRemote | None | Failure:
        """Give the commits of `base` the cached branches lack, or None for none."""
        ...

    async def push_commit(
        self, repo: str, snapshot: str, message: str, author: str
    ) -> str | Failure:
        """Give the id of the commit `commit_for_push` would make, writing nothing."""
        ...

    async def commit_for_push(
        self, repo: str, workspace_id: str, snapshot: str, message: str, author: str
    ) -> str | Failure:
        """Make the commit of `snapshot` to push, by `author`, and give it.

        `author` is `Name <address>`, as `author_parts` takes it, and is
        the committer too. Any other `author` is invalid input.
        """
        ...

    async def push(self, repo: str, commit: str, workspace_id: str) -> str | Failure:
        """Push `commit` to `lamplighter/<workspace_id>`, and give it."""
        ...

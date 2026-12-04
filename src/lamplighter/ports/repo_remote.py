"""The port that fetches a pull request into the stage, reads branches and pushes."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from lamplighter.ports.failure import Failure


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


class RepoRemote(Protocol):
    """Fetches a pull request into the stage, reads branches, pushes one commit.

    Callers can rely on this:

    - Your checkout is never read or written by any method.
    - `fetch_pull` writes only the workspace's refs under
      `refs/lamplighter/` and objects in the stage. A fetched tree is
      never checked out by this port.
    - `fetch_pull` and `fetch_branches` hold the stage's lock while
      they write it, and make the stage when it is missing.
    - `fetch_branches` writes only `refs/lamplighter/heads/*` and
      objects in the stage: a cache of the remote's branches.
    - `branches` reads the remote's branch tips and writes nothing.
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

    async def branches(self, repo: str) -> Mapping[str, str] | Failure:
        """Give the remote's branch tips, by name, writing nothing."""
        ...

    async def push(self, repo: str, commit: str, workspace_id: str) -> str | Failure:
        """Push `commit` to `lamplighter/<workspace_id>`, and give it."""
        ...

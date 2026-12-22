"""A remote of made-up repositories kept in memory, for tests."""

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass

from lamplighter.adapters.in_memory.made_up_stage import MadeUpStage
from lamplighter.adapters.in_memory.workspace import (
    MadeUpRepo,
    commit_of_files,
    commit_of_save,
    joined_repo,
)
from lamplighter.ports import (
    Failure,
    NotOnRemote,
    PartSave,
    PullHeads,
    author_parts,
    folders_of,
    repos_in,
)

_SOURCE = "InMemoryRepoRemote"


@dataclass(frozen=True, slots=True)
class MadeUpPull:
    """A made-up pull request: the branch of the made-up repository holding its head.

    `own` says the repository itself has that branch. A fork's head is a
    branch of the made-up repository only so a copy can be made of it: the
    remote does not list it. Git would not take a fork's branch name as a
    base, and the fake would, so a test never names one as a base. A
    commit is named by its files alone, so a fork whose files match one of
    your branches would count as your own: give a fork files of its own.
    """

    head_branch: str
    own: bool


class InMemoryRepoRemote:
    """A remote of made-up repositories and pull requests. Satisfies RepoRemote.

    A commit is named as the fake workspace names it, so a copy can be made
    at a fetched head. Each made-up branch is one commit with no history,
    so the fake takes the base's tip as where a pull request parted from
    it. `signed_in` False stands for a missing sign-in, which only a push
    needs, as a public repository's fetch needs none. A push takes only a
    commit the fake knows: a made-up branch's tip, a fork's head included.
    Git's stage holds a fork's head only once its pull is fetched, so a
    test fetches a fork's pull before it pushes that head. A commit made
    for a push is named from its snapshot, message and author, and can
    be pushed too; its snapshot is a made-up branch's tip or a save the
    fake workspace kept on the shared stage. A made-up branch's commit is
    subject `The <branch> branch`, by `A made-up author`, as the made-up
    remotes of the tests name theirs, and counts as one commit when the
    remote lacks it.
    """

    def __init__(
        self,
        repos: Mapping[str, MadeUpRepo],
        pulls: Mapping[str, Mapping[int, MadeUpPull]],
        signed_in: bool = True,
        stage: MadeUpStage | None = None,
    ) -> None:
        """Serve the made-up `repos` and their `pulls`, by repository and number.

        Each fetched pull request is kept in `stage`, which a fake
        workspace given the same stage makes a review's copy from.
        """
        self._repos = repos
        self._pulls = pulls
        self.signed_in = signed_in
        self._stage = MadeUpStage() if stage is None else stage
        self._pushed: dict[str, dict[str, str]] = {}
        # Each commit made for a push, by repository, with its snapshot.
        self._made: dict[str, dict[str, str]] = {}

    async def fetch_pull(
        self, repo: str, number: int, base_branch: str, workspace_id: str
    ) -> PullHeads | Failure:
        """Give the pull request's head and base, as a fetch would."""
        made_up = self._repos.get(repo)
        if made_up is None:
            return _invalid(f"No repository is named {repo}.")
        pull = self._pulls.get(repo, {}).get(number)
        if pull is None:
            return _invalid(f"Pull request #{number} of {repo} is not there.")
        tips = self._tips(repo, made_up)
        if base_branch not in tips:
            return _invalid(f"The branch {base_branch} of {repo} is not there.")
        head = commit_of_files(made_up.branches[pull.head_branch])
        base = tips[base_branch]
        heads = PullHeads(head, base_branch, base, base, head in tips.values())
        self._stage.pulls[(repo, workspace_id)] = heads
        return heads

    async def fetch_branches(self, repo: str) -> Mapping[str, str] | Failure:
        """Give the remote's branch tips, as a fetch into the cache would."""
        return await self.branches(repo)

    async def fetch_for_copy(self, name: str) -> str | Failure:
        """Give the commit of the default branch, or the joined one of several."""
        for repo in repos_in(name):
            if repo not in self._repos:
                return _invalid(f"No repository is named {repo}.")
        made_up = self._copied(name)
        return commit_of_files(made_up.branches[made_up.default_branch])

    async def part_save(
        self, name: str, repo: str, base: str, snapshot: str
    ) -> PartSave | None | Failure:
        """Give the files of `snapshot` in the folder of `repo` as a save of it."""
        if repo not in repos_in(name):
            return _invalid(f"{repo} is not one of {name}.")
        files = self._stage.saves.get((name, snapshot))
        if files is None or base != await self.fetch_for_copy(name):
            return _invalid(f"The stage of {name} lacks {snapshot!r} or {base!r}.")
        folder = f"{folders_of(name)[repo]}/"
        own = {
            path.removeprefix(folder): file
            for path, file in files.items()
            if path.startswith(folder)
        }
        made_up = self._repos[repo]
        start = commit_of_files(made_up.branches[made_up.default_branch])
        commit = commit_of_save(own)
        if commit == start:
            return None
        self._stage.saves[(repo, commit)] = own
        return PartSave(start, commit)

    def _copied(self, name: str) -> MadeUpRepo:
        one = repos_in(name) == (name,)
        return self._repos[name] if one else joined_repo(self._repos, name)

    async def branches(self, repo: str) -> Mapping[str, str] | Failure:
        """Give the remote's branch tips, by name."""
        made_up = self._repos.get(repo)
        if made_up is None:
            return _invalid(f"No repository is named {repo}.")
        return self._tips(repo, made_up)

    async def not_on_remote(self, repo: str, base: str) -> NotOnRemote | None | Failure:
        """Give the commit `base` when the remote lacks it, or None."""
        made_up = self._repos.get(repo)
        if made_up is None:
            return _invalid(f"No repository is named {repo}.")
        if base in self._tips(repo, made_up).values():
            return None
        for name, files in made_up.branches.items():
            if commit_of_files(files) == base:
                return NotOnRemote(1, f"The {name} branch", "A made-up author")
        return _invalid(f"The stage of {repo} has no commit {base!r}.")

    async def push_commit(
        self, repo: str, snapshot: str, message: str, author: str
    ) -> str | Failure:
        """Give the commit `commit_for_push` would make, keeping nothing."""
        return self._named(repo, snapshot, message, author)

    async def commit_for_push(
        self, repo: str, workspace_id: str, snapshot: str, message: str, author: str
    ) -> str | Failure:
        """Give a commit named from `snapshot`, `message` and `author`, and keep it."""
        del workspace_id
        made = self._named(repo, snapshot, message, author)
        if not isinstance(made, Failure):
            self._made.setdefault(repo, {})[made] = snapshot
        return made

    def _named(
        self, repo: str, snapshot: str, message: str, author: str
    ) -> str | Failure:
        made_up = self._repos.get(repo)
        if made_up is None:
            return _invalid(f"No repository is named {repo}.")
        saved = {commit for name, commit in self._stage.saves if name == repo}
        if snapshot not in {*self._held(made_up), *saved}:
            return _invalid(f"The stage of {repo} has no commit {snapshot!r}.")
        if author_parts(author) is None:
            return _invalid(f"{author!r} is not 'Name <address>'.")
        named = "\0".join((snapshot, message, author)).encode()
        return hashlib.sha1(named, usedforsecurity=False).hexdigest()

    async def push(self, repo: str, commit: str, workspace_id: str) -> str | Failure:
        """Set `lamplighter/<workspace_id>` to `commit`, as a forced push would."""
        made_up = self._repos.get(repo)
        if made_up is None:
            return _invalid(f"No repository is named {repo}.")
        held = {*self._held(made_up), *self._made.get(repo, {})}
        if commit not in held:
            return _invalid(f"The stage of {repo} has no commit {commit!r}.")
        if not self.signed_in:
            return Failure(
                kind="needs_user",
                effect="none",
                message="The push has no sign-in: add the GitHub token first.",
                source=_SOURCE,
            )
        self._pushed.setdefault(repo, {})[f"lamplighter/{workspace_id}"] = commit
        return commit

    def _held(self, made_up: MadeUpRepo) -> set[str]:
        return {commit_of_files(files) for files in made_up.branches.values()}

    def _tips(self, repo: str, made_up: MadeUpRepo) -> dict[str, str]:
        # A fork's head is held as a branch only so a copy can be made of
        # it; the remote itself does not have it.
        pulls = self._pulls.get(repo, {}).values()
        forks = {pull.head_branch for pull in pulls if not pull.own}
        tips = {
            name: commit_of_files(files)
            for name, files in made_up.branches.items()
            if name not in forks
        }
        return {**tips, **self._pushed.get(repo, {})}


def _invalid(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=_SOURCE)

"""Puts several repositories in one tree, a folder for each, and takes one out again.

A copy of several repositories is made and saved as a copy of one is. So
the stage it comes from holds one commit whose tree has a folder for each
repository, and whose parents are the commits they are at, in the order of
their names. To push one of them, what a save holds in its folder becomes a
commit on its own parent, in its own stage.
"""

import os

from lamplighter.adapters.file_lock import held
from lamplighter.adapters.stage import (
    REMOTE_DEFAULT,
    make_stage,
    stage_lock,
    stage_path,
)
from lamplighter.adapters.stage_git import EMPTY_TREE, StageGit
from lamplighter.ports import Failure, PartSave, folders_of, repos_in

# Whose commits these are. None is ever pushed: a push makes its own, by you.
_AUTHOR = "Lamplighter <lamplighter@localhost.invalid>"


class JoinedStages:
    """Joins the stages of several repositories. Not a port."""

    def __init__(self, root: str, git: StageGit) -> None:
        """Use the stages under the copies' folder `root`."""
        self._root = root
        self._git = git

    async def join(self, name: str) -> str | Failure:
        """Make the one commit of the repositories in `name`, as each was last fetched.

        Its date is the newest of theirs, so the same commits make the same one.
        """
        stage = stage_path(self._root, name)
        async with held(stage_lock(self._root, name)):
            if not os.path.isdir(stage):
                made = await make_stage(self._git, stage)
                if made is not None:
                    return made
            commits: list[str] = []
            for repo in repos_in(name):
                commit = await self._brought(stage_path(self._root, repo), stage)
                if isinstance(commit, Failure):
                    return commit
                commits.append(commit)
            joined = await self._joined(stage, name, commits)
            if isinstance(joined, Failure):
                return joined
            pointed = await self._read(stage, "update-ref", REMOTE_DEFAULT, joined)
        return pointed if isinstance(pointed, Failure) else joined

    async def part_save(
        self, name: str, repo: str, base: str, snapshot: str
    ) -> PartSave | None | Failure:
        """Give what `snapshot` holds of `repo` as a commit in its own stage."""
        joined, own = stage_path(self._root, name), stage_path(self._root, repo)
        place = repos_in(name).index(repo) + 1
        parent = await self._read(joined, "rev-parse", "--verify", f"{base}^{place}")
        if isinstance(parent, Failure):
            return parent
        folder = folders_of(name)[repo]
        before = await self._tree(joined, base, folder)
        tree = await self._tree(joined, snapshot, folder)
        if isinstance(before, Failure):
            return before
        if isinstance(tree, Failure):
            return tree
        if tree == before:
            return None
        date = await self._read(joined, "show", "-s", "--format=%ct", snapshot, "--")
        if isinstance(date, Failure):
            return date
        commit = await self._commit(joined, tree, [parent], int(date), "A save")
        if isinstance(commit, Failure):
            return commit
        async with held(stage_lock(self._root, repo)):
            brought = await self._read(own, "fetch", "-q", "--no-tags", joined, commit)
        return brought if isinstance(brought, Failure) else PartSave(parent, commit)

    async def _brought(self, own: str, joined: str) -> str | Failure:
        # The repository was fetched into its own stage, so this copies from
        # one folder of this Mac to another.
        commit = await self._read(own, "rev-parse", "--verify", REMOTE_DEFAULT)
        if isinstance(commit, Failure):
            return commit
        fetched = await self._read(joined, "fetch", "-q", "--no-tags", own, commit)
        return fetched if isinstance(fetched, Failure) else commit

    async def _joined(self, stage: str, name: str, commits: list[str]) -> str | Failure:
        dates = await self._read(stage, "show", "-s", "--format=%ct", *commits, "--")
        if isinstance(dates, Failure):
            return dates
        entries: list[str] = []
        folders = folders_of(name)
        for repo, commit in zip(repos_in(name), commits, strict=True):
            tree = await self._read(
                stage, "rev-parse", "--verify", f"{commit}^{{tree}}"
            )
            if isinstance(tree, Failure):
                return tree
            entries.append(f"040000 tree {tree}\t{folders[repo]}\n")
        joined = await self._read(stage, "mktree", stdin="".join(entries))
        if isinstance(joined, Failure):
            return joined
        newest = max(int(date) for date in dates.split())
        message = f"Several repositories: {', '.join(repos_in(name))}"
        return await self._commit(stage, joined, commits, newest, message)

    async def _tree(self, stage: str, commit: str, folder: str) -> str | Failure:
        # A folder the save no longer has, or has as a file, holds nothing.
        listed = await self._read(stage, "ls-tree", "-d", "-z", commit)
        if isinstance(listed, Failure):
            return listed
        for line in listed.split("\0"):
            entry, _, name = line.partition("\t")
            if name == folder and entry.split(" ")[1] == "tree":
                return entry.split(" ")[2]
        return EMPTY_TREE

    async def _commit(
        self, stage: str, tree: str, parents: list[str], seconds: int, message: str
    ) -> str | Failure:
        by = f"{_AUTHOR} {seconds} +0000"
        lines = [f"tree {tree}", *(f"parent {parent}" for parent in parents)]
        lines += [f"author {by}", f"committer {by}", "", message, ""]
        args = ("hash-object", "-t", "commit", "-w", "--stdin")
        return await self._read(stage, *args, stdin="\n".join(lines))

    async def _read(
        self, stage: str, *args: str, stdin: str | None = None
    ) -> str | Failure:
        given = None if stdin is None else stdin.encode()
        ran = await self._git.run(stage, args, given)
        if isinstance(ran, Failure):
            return ran
        if ran.code != 0:
            return Failure(
                kind="unavailable",
                effect="none",
                message=f"git {args[0]} failed: {ran.error_line()}",
                source=self._git.source,
            )
        return ran.out.decode("utf-8", "surrogateescape").strip()

"""The repository remote that runs the stage's git against your GitHub remotes."""

import os
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path

from lamplighter.adapters.file_lock import held
from lamplighter.adapters.git_remote.joined import JoinedStages
from lamplighter.adapters.stage import (
    REMOTE_DEFAULT,
    REMOTE_HEADS,
    make_root,
    make_stage,
    stage_lock,
    stage_path,
)
from lamplighter.adapters.stage_git import ProcessEnd, StageGit
from lamplighter.ports import (
    Failure,
    NotOnRemote,
    PartSave,
    PullHeads,
    Secret,
    author_parts,
    repos_in,
)

_SOURCE = "GitRemote"
_HELPER = str(Path(__file__).with_name("credential_helper.py"))
# Far past any GitHub token, and within any pipe's buffer, so the write
# into the pipe never waits on a reader.
_MOST_TOKEN_BYTES = 4096
_COMMIT = re.compile(r"[0-9a-f]{40}")
# What git says when the sign-in is missing or refused. GitHub answers a
# private repository it will not show you as one that is not there.
_SIGN_IN = (
    "Authentication failed",
    "could not read Username",
    "could not read Password",
    "terminal prompts disabled",
    "Repository not found",
    "Permission to",
    "returned error: 403",
)
_NOT_THERE = ("couldn't find remote ref",)
# How `push --porcelain` begins the summary of a branch the remote said
# it did not move. Its other `!` line, `[remote failure]`, means git
# heard nothing about the branch after sending it, so it may have moved.
_REFUSALS = ("[rejected]", "[remote rejected]")
# What GitHub says when the token may not push a change, as one that
# touches `.github/workflows/` without the workflow permission.
_TOKEN_MAY_NOT = "refusing to allow"
_MOST_REASON_CHARS = 300


def script_helper(python: str) -> tuple[str, ...]:
    """Give the command that hands git the token, run as a script by `python`."""
    return (python, "-I", _HELPER)


class GitRemote:
    """Fetches pull requests and branches into the stage, and pushes.

    Satisfies RepoRemote.

    `remotes` gives each repository's `https` URL. `token` gives the token
    of the GitHub account the repository it is given is reached with, and is
    asked at each call that may use it. A
    fetch goes on without one, as a public repository needs none, and when
    the remote then refuses, the failure says why there is no token.
    `helper` is the command that hands git the token, whose next word is the
    pipe it is read from (see `script_helper`).
    """

    def __init__(
        self,
        root: str,
        remotes: Mapping[str, str],
        git: str,
        path: str,
        helper: tuple[str, ...],
        token: Callable[[str], Awaitable[Secret | Failure]],
    ) -> None:
        """Use the stages under the copies' folder `root`, running `git` with `path`."""
        self._root = root
        self._remotes = remotes
        self._git = StageGit(git, os.path.join(root, "home-git"), path, _SOURCE)
        self._joined = JoinedStages(root, self._git)
        self._helper = helper
        self._token_now = token

    async def fetch_pull(
        self, repo: str, number: int, base_branch: str, workspace_id: str
    ) -> PullHeads | Failure:
        """Fetch pull request `number` and `base_branch` for this workspace."""
        url = self._remotes.get(repo)
        if url is None:
            return _invalid(f"{repo} has no remote.")
        if number < 1:
            return _invalid(f"#{number} is not a pull request's number.")
        stage = stage_path(self._root, repo)
        head_ref = f"refs/lamplighter/pulls/{workspace_id}"
        base_ref = f"refs/lamplighter/remote/{workspace_id}"
        for ref in (f"refs/heads/{base_branch}", head_ref):
            refused = await self._refused_ref(stage, ref)
            if refused is not None:
                return refused
        token = await self._token(repo)
        if isinstance(token, Failure) and token.kind != "needs_user":
            return token
        refspecs = [
            f"+refs/pull/{number}/head:{head_ref}",
            f"+refs/heads/{base_branch}:{base_ref}",
        ]
        make_root(self._root)
        async with held(stage_lock(self._root, repo)):
            fetched = await self._fetch(stage, url, refspecs, token)
            if isinstance(fetched, Failure):
                return fetched
            heads = await self._read(stage, ["rev-parse", head_ref, base_ref])
            if isinstance(heads, Failure):
                return heads
            head, base = heads.out.decode().split()
            parted = await self._read(stage, ["merge-base", head, base])
        if isinstance(parted, Failure):
            return parted
        tips = await self.branches(repo)
        if isinstance(tips, Failure):
            return tips
        merge_base = parted.out.decode().strip()
        return PullHeads(head, base_branch, base, merge_base, head in tips.values())

    async def fetch_branches(self, repo: str) -> Mapping[str, str] | Failure:
        """Fetch the remote's branches into the stage's cache, by name."""
        url = self._remotes.get(repo)
        if url is None:
            return _invalid(f"{repo} has no remote.")
        token = await self._token(repo)
        if isinstance(token, Failure) and token.kind != "needs_user":
            return token
        stage = stage_path(self._root, repo)
        make_root(self._root)
        async with held(stage_lock(self._root, repo)):
            fetched = await self._fetch(
                stage,
                url,
                [
                    "--prune",
                    f"+refs/heads/*:{REMOTE_HEADS}*",
                    f"+HEAD:{REMOTE_DEFAULT}",
                ],
                token,
            )
            if isinstance(fetched, Failure):
                return fetched
            listed = await self._read(
                stage,
                ["for-each-ref", "--format=%(objectname) %(refname)", REMOTE_HEADS],
            )
        if isinstance(listed, Failure):
            return listed
        return _tips(listed.out, REMOTE_HEADS)

    async def fetch_for_copy(self, name: str) -> str | Failure:
        """Fetch what a new copy starts from, and give its commit."""
        repos = repos_in(name)
        for repo in repos:
            fetched = await self.fetch_branches(repo)
            if isinstance(fetched, Failure):
                return fetched
        if len(repos) > 1:
            return await self._joined.join(name)
        stage = stage_path(self._root, name)
        commit = await self._read(stage, ["rev-parse", "--verify", REMOTE_DEFAULT])
        return commit if isinstance(commit, Failure) else commit.out.decode().strip()

    async def part_save(
        self, name: str, repo: str, base: str, snapshot: str
    ) -> PartSave | None | Failure:
        """Give what `snapshot`, of a copy made at `base`, holds of `repo`."""
        if repo not in repos_in(name):
            return _invalid(f"{repo} is not one of {name}.")
        for commit in (base, snapshot):
            if not await self._holds_commit(stage_path(self._root, name), commit):
                return _invalid(f"The stage of {name} has no commit {commit!r}.")
        return await self._joined.part_save(name, repo, base, snapshot)

    async def branches(self, repo: str) -> Mapping[str, str] | Failure:
        """Give the remote's branch tips, by name, writing nothing."""
        url = self._remotes.get(repo)
        if url is None:
            return _invalid(f"{repo} has no remote.")
        token = await self._token(repo)
        if isinstance(token, Failure) and token.kind != "needs_user":
            return token
        # `ls-remote` with a URL reads no repository, so a stage that is
        # not made yet is no matter.
        stage = stage_path(self._root, repo)
        args = ["ls-remote", "--heads", url]
        listed = _checked(await self._reach(stage, args, token), "ls-remote", token)
        if isinstance(listed, Failure):
            return listed
        return _tips(listed.out.replace(b"\t", b" "), "refs/heads/")

    async def not_on_remote(self, repo: str, base: str) -> NotOnRemote | None | Failure:
        """Give the commits of `base` the cached branches lack, or None for none."""
        stage = stage_path(self._root, repo)
        if not await self._holds_commit(stage, base):
            return _invalid(f"The stage of {repo} has no commit {base!r}.")
        # One `--not`, so every branch of the cache is a tip to leave out;
        # `--glob` names refs, where a bare pattern would name paths.
        beyond = [base, "--not", f"--glob={REMOTE_HEADS}*"]
        async with held(stage_lock(self._root, repo)):
            counted = await self._read(stage, ["rev-list", "--count", *beyond])
            if isinstance(counted, Failure):
                return counted
            newest = await self._read(
                stage, ["log", "-1", "--format=%an%x00%s", *beyond, "--"]
            )
        if isinstance(newest, Failure):
            return newest
        count = int(counted.out.decode())
        if count == 0:
            return None
        author, subject = (
            newest.out.decode("utf-8", "replace").rstrip("\n").split("\0", 1)
        )
        return NotOnRemote(count, subject, author)

    async def push_commit(
        self, repo: str, snapshot: str, message: str, author: str
    ) -> str | Failure:
        """Give the id of the commit `commit_for_push` would make, writing nothing."""
        stage = stage_path(self._root, repo)
        text = await self._commit_text(stage, repo, snapshot, message, author)
        if isinstance(text, Failure):
            return text
        return await self._hashed(
            stage, ["hash-object", "-t", "commit", "--stdin"], text
        )

    async def commit_for_push(
        self, repo: str, workspace_id: str, snapshot: str, message: str, author: str
    ) -> str | Failure:
        """Make the commit of `snapshot` to push, by `author`, and give it."""
        stage = stage_path(self._root, repo)
        ref = f"refs/lamplighter/push/{workspace_id}"
        refused = await self._refused_ref(stage, ref)
        if refused is not None:
            return refused
        text = await self._commit_text(stage, repo, snapshot, message, author)
        if isinstance(text, Failure):
            return text
        write = ["hash-object", "-t", "commit", "-w", "--stdin"]
        async with held(stage_lock(self._root, repo)):
            made = await self._hashed(stage, write, text)
            if isinstance(made, Failure):
                return made
            pointed = await self._read(stage, ["update-ref", ref, made])
        return pointed if isinstance(pointed, Failure) else made

    async def _commit_text(
        self, stage: str, repo: str, snapshot: str, message: str, author: str
    ) -> bytes | Failure:
        # The commit is written out here, not by `commit-tree`, so the id
        # can be worked out without writing it: the snapshot's tree on its
        # one parent, the base, with its date in UTC as both dates, so the
        # same snapshot and message always make the same commit.
        identity = author_parts(author)
        if identity is None:
            return _invalid(f"{author!r} is not 'Name <address>'.")
        if not await self._holds_commit(stage, snapshot):
            return _invalid(f"The stage of {repo} has no commit {snapshot!r}.")
        shown = await self._read(
            stage, ["show", "-s", "--format=%T %ct %P", snapshot, "--"]
        )
        if isinstance(shown, Failure):
            return shown
        tree, seconds, *parents = shown.out.decode().split()
        if len(parents) != 1:
            return _invalid(f"The snapshot {snapshot} has no one parent.")
        name, address = identity
        made_by = f"{name} <{address}> {seconds} +0000"
        # A message ends with a newline, as `git commit` leaves it.
        body = message if message.endswith("\n") else f"{message}\n"
        head = (
            f"tree {tree}\nparent {parents[0]}\nauthor {made_by}\ncommitter {made_by}\n"
        )
        return f"{head}\n{body}".encode()

    async def _hashed(
        self, stage: str, args: Sequence[str], text: bytes
    ) -> str | Failure:
        # `hash-object` checks a commit's form before it names it, so a
        # name git would refuse is refused here too.
        ran = await self._git.run(stage, args, text)
        if isinstance(ran, Failure):
            return ran
        if ran.code != 0:
            return _invalid(f"git refused the commit: {ran.error_line()}")
        return ran.out.decode().strip()

    async def push(self, repo: str, commit: str, workspace_id: str) -> str | Failure:
        """Push `commit` to `lamplighter/<workspace_id>`, and give it."""
        url = self._remotes.get(repo)
        if url is None:
            return _invalid(f"{repo} has no remote.")
        stage = stage_path(self._root, repo)
        branch = f"refs/heads/lamplighter/{workspace_id}"
        refused = await self._refused_ref(stage, branch)
        if refused is not None:
            return refused
        # A name or an empty source would push another commit, or delete
        # the branch, so only a full id the stage holds goes in the refspec.
        if not await self._holds_commit(stage, commit):
            return _invalid(f"The stage of {repo} has no commit {commit!r}.")
        token = await self._token(repo)
        if isinstance(token, Failure):
            return _no_token_to_push(url, token)
        args = ["push", "--porcelain", "--force", url, f"{commit}:{branch}"]
        ran = await self._reach(stage, args, token)
        if isinstance(ran, Failure):
            # Git gave no word on the branch, as when it was stopped past its
            # time, so it may have moved the branch first.
            return replace(ran, effect="unknown")
        flag, summary = _push_status(ran.out, branch)
        if flag == "!" and summary.startswith(_REFUSALS):
            return _rejected(summary)
        if ran.code == 0:
            return commit
        failed = _failure_of(ran, "push", token)
        # With no word on the branch, the connection may have gone after
        # the remote moved it.
        return (
            replace(failed, effect="unknown")
            if failed.kind == "unavailable"
            else failed
        )

    async def _fetch(
        self, stage: str, url: str, refspecs: Sequence[str], token: Secret | Failure
    ) -> ProcessEnd | Failure:
        # Called with the stage's lock held, so the stage is made once.
        if not os.path.isdir(stage):
            made = await make_stage(self._git, stage)
            if made is not None:
                return made
        args = ["fetch", "--no-tags", url, *refspecs]
        return _checked(await self._reach(stage, args, token), "fetch", token)

    async def _reach(
        self, stage: str, args: Sequence[str], token: Secret | Failure
    ) -> ProcessEnd | Failure:
        """Run git against the remote, the token in a pipe only the helper reads.

        With no token, the pipe is empty and the helper gives git nothing.
        """
        reading, writing = os.pipe()
        try:
            try:
                value = b"" if isinstance(token, Failure) else token.reveal().encode()
                os.write(writing, value)
            finally:
                os.close(writing)
            helper = (*self._helper, str(reading))
            return await self._git.run_reaching_github(stage, args, helper, reading)
        finally:
            os.close(reading)

    async def _read(self, stage: str, args: Sequence[str]) -> ProcessEnd | Failure:
        ran = await self._git.run(stage, args)
        if isinstance(ran, Failure) or ran.code == 0:
            return ran
        return _invalid(f"git {args[0]} found nothing: {ran.error_line()}")

    async def _holds_commit(self, stage: str, commit: str) -> bool:
        # Only a full id goes on git's command line, never a name or an
        # option, so a ref cannot stand in for the commit meant.
        if _COMMIT.fullmatch(commit) is None or not os.path.isdir(stage):
            return False
        ran = await self._git.run(stage, ["cat-file", "-e", f"{commit}^{{commit}}"])
        return not isinstance(ran, Failure) and ran.code == 0

    async def _refused_ref(self, stage: str, ref: str) -> Failure | None:
        # Each name goes into a refspec, so `:`, `*` and the like are
        # refused here, before git reaches the remote. The check reads no
        # repository.
        ran = await self._git.run(stage, ["check-ref-format", ref])
        if isinstance(ran, Failure):
            return ran
        if ran.code != 0:
            return _invalid(f"{ref!r} is not a name git takes.")
        return None

    async def _token(self, repo: str) -> Secret | Failure:
        """Give the token, or the failure that says why there is none."""
        found = await self._token_now(repo)
        if isinstance(found, Failure):
            return found
        if len(found.reveal().encode()) > _MOST_TOKEN_BYTES:
            return Failure(
                kind="needs_user",
                effect="none",
                message="What GitHub is signed in with is not a GitHub token.",
                source=_SOURCE,
            )
        return found


def _tips(listing: bytes, prefix: str) -> dict[str, str]:
    tips: dict[str, str] = {}
    for line in listing.decode().splitlines():
        commit, ref = line.split(" ", 1)
        tips[ref.removeprefix(prefix)] = commit
    return tips


def _push_status(out: bytes, branch: str) -> tuple[str, str]:
    """Give the flag and summary `push --porcelain` wrote for `branch`, or empty."""
    for line in out.decode("utf-8", "replace").splitlines():
        parts = line.split("\t")
        if len(parts) == 3 and parts[1].endswith(f":{branch}"):
            return parts[0], parts[2]
    return "", ""


def _checked(
    ran: ProcessEnd | Failure, command: str, token: Secret | Failure
) -> ProcessEnd | Failure:
    if isinstance(ran, Failure) or ran.code == 0:
        return ran
    return _failure_of(ran, command, token)


def _failure_of(ran: ProcessEnd, command: str, token: Secret | Failure) -> Failure:
    said = ran.err.decode("utf-8", "replace")
    if any(sign in said for sign in _SIGN_IN):
        return _refused(command, token)
    if any(sign in said for sign in _NOT_THERE):
        return _invalid(f"git {command}: {ran.error_line()}")
    return Failure(
        kind="unavailable",
        effect="none",
        message=f"git {command} failed: {ran.error_line()}",
        source=_SOURCE,
    )


def _refused(command: str, token: Secret | Failure) -> Failure:
    if isinstance(token, Failure):
        return Failure(
            kind="needs_user",
            effect="none",
            message=f"GitHub refused the git {command}. {token.message}",
            source=_SOURCE,
            cause=token,
        )
    return Failure(
        kind="needs_user",
        effect="none",
        message=(
            f"GitHub refused the git {command}: its token can't reach this"
            " repository. Pick the repository for the token on GitHub."
        ),
        source=_SOURCE,
    )


def _rejected(summary: str) -> Failure:
    # The remote said the branch did not move, so the push surely did not
    # happen. The remote's reason is cut, as it is the remote's text.
    reason = summary[:_MOST_REASON_CHARS]
    if _TOKEN_MAY_NOT in summary:
        return Failure(
            kind="needs_user",
            effect="none",
            message=f"The token may not push this change: {reason}",
            source=_SOURCE,
        )
    return Failure(
        kind="denied",
        effect="none",
        message=f"The remote refused the push: {reason}",
        source=_SOURCE,
    )


def _no_token_to_push(url: str, token: Failure) -> Failure:
    if token.kind != "needs_user":
        return token
    return Failure(
        kind="needs_user",
        effect="none",
        message=f"A push to {url} needs GitHub to be connected. {token.message}",
        source=_SOURCE,
        cause=token,
    )


def _invalid(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=_SOURCE)

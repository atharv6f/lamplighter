"""Copies of your repositories made with git, one per task, apart from yours.

Each repository has a stage: a bare repository the harness alone writes,
which fetches your branches and takes in each save. A copy is a folder
of its own with a `.git` the agent may write. A save is made behind the
copy's wall with a git folder of the harness's in the scratch, and comes
out as a pack that the stage checks before its branch moves.
"""

import contextlib
import json
import math
import os
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import cast

from lamplighter.adapters.durable_files import sync_folder, write_durably
from lamplighter.adapters.file_lock import held
from lamplighter.adapters.git_workspace import uv_env
from lamplighter.adapters.git_workspace.command_end import ended
from lamplighter.adapters.remove_tree import remove_tree
from lamplighter.adapters.stage import (
    REMOTE_DEFAULT,
    REMOTE_HEADS,
    folder_name,
    make_root,
    make_stage,
    stage_lock,
    stage_path,
)
from lamplighter.adapters.stage_git import OPTIONS, ProcessEnd, StageGit
from lamplighter.adapters.uv_offline import cache_lock, clone, sync_command
from lamplighter.adapters.wall_files import Unread, read_regular
from lamplighter.ports import (
    LINK_MODE,
    SAVE_GIT,
    SNAPSHOT,
    VENV,
    ChangedFile,
    ChangeStatus,
    Command,
    CopyWall,
    Executor,
    Failure,
    FrozenPath,
    JsonValue,
    Snapshot,
    TestRules,
    TreeEntry,
    WallProcesses,
    WorkspaceHandle,
    WorkspaceInfo,
    WorkspaceMode,
    WorkspaceRequest,
    frozen_set,
    frozen_size_problem,
    is_above,
    is_plain_python,
    is_python_path,
    is_runner_name,
    is_under,
    protected_paths,
    review_rules,
    to_plain,
    tree_problem,
)

_SOURCE = "GitWorkspace"
# The second version keeps the test rules the copy was made under. The third calls
# `kept_here` what the second called `private`, and both are read.
_RECORD_VERSION = 3
_SAVE_SCRIPT = (Path(__file__).parent / "save_script.sh").read_text()
# A save's own time limit, and the most output of it that is kept.
_SAVE_MS = 300_000
_CAPTURE = 65_536
_MOST_PACK_BYTES = 50 * 1024 * 1024
_MOST_COMMIT_BYTES = 64
_MOST_DIFF_BYTES = 4 * 1024 * 1024
_HEX40 = re.compile(r"[0-9a-f]{40}")
# What git names a file that is not there.
_ZERO = "0" * 40
# An id becomes a folder's name, so it may hold nothing that leads out.
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
# The name and address on a save, never yours.
_HARNESS = ("Lamplighter", "lamplighter@localhost.invalid")
# Where the branches of a repository in a folder of yours are kept.
_YOUR_HEADS = "refs/source/heads/"
_DIFF = ("--no-ext-diff", "--no-textconv", "--no-renames")
_STATUS: dict[str, ChangeStatus] = {
    "A": "added",
    "D": "deleted",
    "M": "modified",
    "T": "type_changed",
}


@dataclass(frozen=True, slots=True)
class GitRepo:
    """One of your repositories as the workspace copies it.

    `path` is the folder that holds its `.git`, or None for one that is only
    on GitHub, and `default_branch` its branch, or None for the one GitHub
    says is its default. `rules` are its tests' rules, whose protected paths
    and runner names are frozen in a code copy. A review's copy freezes none
    of them.
    """

    name: str
    path: str | None
    default_branch: str | None
    rules: TestRules

    @property
    def heads(self) -> str:
        """Give where the stage keeps this repository's branches."""
        return REMOTE_HEADS if self.path is None else _YOUR_HEADS


@dataclass(frozen=True, slots=True)
class _Save:
    commit: str | None
    problem: str | None


@dataclass(frozen=True, slots=True)
class _Record:
    workspace_id: str
    request: WorkspaceRequest
    handle: WorkspaceHandle
    state: str
    tainted: bool
    kept_here: bool
    # When a run kept on this Mac last worked in the copy, or None.
    kept_at: str | None
    created_at: str
    last_save: _Save | None
    rules: JsonValue


class GitWorkspace:
    """Copies made with git under `root`, of the repositories in `repos`.

    Satisfies Workspace. Every git call outside a wall is the stage's git,
    which reads no config but the repository's own and reaches only paths
    on this Mac. Every command in a copy after its checkout runs behind
    the wall that `walls` puts up for it.
    """

    def __init__(
        self,
        root: str,
        repos: Mapping[str, GitRepo],
        git: str,
        uv: str,
        path: str,
        walls: Callable[[CopyWall], Executor],
        processes: WallProcesses,
        fetch: Callable[[str], Awaitable[Mapping[str, str] | Failure]],
    ) -> None:
        """Keep copies under `root`, running `git` and `uv` with `path` as PATH.

        `processes` ends what a command left behind a copy's wall. `fetch`
        brings the branches of a repository that is only on GitHub into its
        stage, by its name, or by one joined name those of several, and gives
        the account it fetched each with.
        """
        self._root = Path(root)
        self._repos = repos
        self._git_program = git
        self._uv = uv
        self._path = path
        self._git = StageGit(git, str(self._root / "home-git"), path, _SOURCE)
        self._walls = walls
        self._processes = processes
        self._fetch = fetch
        self._executors: dict[str, Executor] = {}

    async def create(
        self, workspace_id: str, request: WorkspaceRequest, now: str
    ) -> WorkspaceHandle | Failure:
        """Make the copy, or give the one this id already names."""
        if _ID.fullmatch(workspace_id) is None:
            return _invalid(f"The id {workspace_id!r} cannot name a workspace.")
        self._make_folders()
        async with held(self._lock_of(workspace_id)):
            found = self._read(workspace_id)
            if isinstance(found, Failure):
                return found
            if found is not None:
                if found.state != "ready":
                    return _conflict(f"Workspace {workspace_id} was discarded.")
                if found.request != request:
                    return _conflict(f"Workspace {workspace_id} has another request.")
                return self._still_fits(found)
            # A folder with no record was never handed out. What its
            # commands left goes first: the new copy's wall has the same
            # marker and folders, so it would take them in.
            left = await self._end_left(workspace_id)
            if left is not None:
                return left
            removed = self._remove_folders(workspace_id)
            if removed is not None:
                return removed
            return await self._create(workspace_id, request, now)

    def _still_fits(self, record: _Record) -> WorkspaceHandle | Failure:
        """Give a record's handle, if its repository's test rules are as they were.

        The frozen set was worked out under the rules the copy was made
        with. Under other rules it would leave a path unfrozen that the
        tests now take from the base, or freeze one they no longer do.
        """
        repo = self._repos.get(record.request.repo)
        if repo is None:
            return _invalid(f"No repository is named {record.request.repo}.")
        if to_plain(_rules_for(repo, record.request.mode)) != record.rules:
            return _conflict(
                f"The test rules of {repo.name} changed after workspace"
                f" {record.workspace_id} was made. Discard it and start again."
            )
        return _with_marks(record)

    def wall_of(self, handle: WorkspaceHandle) -> CopyWall:
        """Give the wall of a run in the copy a handle names, with its marker.

        Not part of the port: the app builds a run's executor from it, as
        this adapter builds the executors of its own commands.
        """
        return CopyWall(
            handle.folder,
            handle.scratch,
            handle.frozen,
            self._marker(handle.workspace_id),
        )

    async def diff(self, workspace_id: str, now: str) -> Snapshot | Failure:
        """Save the copy as a snapshot, and give its change from the base."""
        if self._read(workspace_id) is None:
            return _unknown(workspace_id)
        async with held(self._lock_of(workspace_id)):
            # Read again under the lock: a discard may have come between.
            record = self._read(workspace_id)
            if isinstance(record, Failure) or record is None:
                return record or _unknown(workspace_id)
            if record.state != "ready":
                return _conflict(f"Workspace {workspace_id} was discarded.")
            saved = await self._save(record, now)
            if isinstance(saved, Failure):
                self._write(replace(record, last_save=_Save(None, saved.message)))
                return saved
            self._write(replace(record, last_save=saved))
        if saved.commit is None:
            return _refused(saved.problem or "The copy was not saved.")
        return await self._change(record.handle.repo, record.handle.base, saved.commit)

    async def newest(self, workspace_id: str) -> Snapshot | None | Failure:
        """Give the outcome of the newest save, without saving."""
        record = self._read(workspace_id)
        if isinstance(record, Failure):
            return record
        if record is None:
            return _unknown(workspace_id)
        if record.last_save is None:
            return None
        if record.last_save.commit is None:
            return _refused(record.last_save.problem or "The copy was not saved.")
        return await self._change(
            record.handle.repo, record.handle.base, record.last_save.commit
        )

    async def base_entries(self, workspace_id: str) -> tuple[TreeEntry, ...] | Failure:
        """Give the entries of the copy's base tree, less its folders."""
        record = self._read(workspace_id)
        if isinstance(record, Failure):
            return record
        if record is None:
            return _unknown(workspace_id)
        # A discard keeps no branch at the base, so a later gc may take it.
        if record.state != "ready":
            return _conflict(f"Workspace {workspace_id} was discarded.")
        stage = self._stage(record.handle.repo)
        found = await self._entries(stage, record.handle.base, folders=False)
        return found if isinstance(found, Failure) else tuple(found)

    async def export(
        self, workspace_id: str, commit: str, dest: str, rules: TestRules
    ) -> None | Failure:
        """Write a snapshot's files into `dest`, protected ones as the base has them."""
        record = self._read(workspace_id)
        if isinstance(record, Failure):
            return record
        if record is None:
            return _unknown(workspace_id)
        if not _is_empty_folder(dest):
            return _invalid(f"The folder {dest} is not an empty folder.")
        if _HEX40.fullmatch(commit) is None or not await self._is_commit(
            record.handle.repo, commit
        ):
            return _invalid(f"The commit {commit} is not in the stage.")
        stage = self._stage(record.handle.repo)
        snapshot = await self._entries(stage, commit, folders=False)
        base = await self._entries(stage, record.handle.base, folders=False)
        if isinstance(snapshot, Failure):
            return snapshot
        if isinstance(base, Failure):
            return base
        return await self._write_entries(stage, _exported(snapshot, base, rules), dest)

    async def discard(self, workspace_id: str) -> None | Failure:
        """Remove the copy, its scratch and its branches, and keep the record."""
        if self._read(workspace_id) is None:
            return _unknown(workspace_id)
        async with held(self._lock_of(workspace_id)):
            record = self._read(workspace_id)
            if isinstance(record, Failure) or record is None:
                return record or _unknown(workspace_id)
            if record.state == "ready":
                self._write(replace(record, state="discarded"))
            elif not os.path.lexists(self._marker(workspace_id)):
                # The wall's marker goes last, once the gc is done and no
                # process is left, so with no marker there is nothing more
                # to do. The service asks again for every discarded copy at
                # each start.
                return None
            executor = self._executors.pop(workspace_id, None)
            if executor is not None:
                executor.kill_all()
            # Before the copy goes, so nothing left behind writes in it as
            # it is removed. The copy is removed all the same when some may
            # still run, since its folders move out of the wall's reach.
            left = await self._end_left(workspace_id)
            finished = await self._finish_discard(record)
            if finished is not None:
                return finished
            if left is not None:
                # The wall's files stay, so the next discard, as each start
                # of the service runs one, ends them again.
                told = f"Workspace {workspace_id} is discarded, but {left.message}"
                return replace(left, effect="done", message=told)
            # Last, so a marker left means a step a kill, a failure or a
            # process still running cut off.
            self._remove_wall_files(workspace_id)
            return None

    async def end_processes(self, workspace_id: str) -> None | Failure:
        """Kill every process left behind the copy's wall."""
        if not os.path.lexists(self._marker(workspace_id)):
            return None
        # Under the lock, so a discard does not take the wall's files away
        # while the kills look for the processes by them.
        async with held(self._lock_of(workspace_id)):
            return await self._end_left(workspace_id)

    async def mark_tainted(self, workspace_id: str) -> None | Failure:
        """Mark the workspace as read by a run that read text from outside."""
        return await self._mark(workspace_id, lambda r: replace(r, tainted=True))

    async def mark_kept_here(self, workspace_id: str, at: str) -> None | Failure:
        """Mark the workspace as worked in by a run kept on this Mac, last at `at`."""
        return await self._mark(
            workspace_id,
            lambda r: replace(r, kept_here=True, kept_at=max(at, r.kept_at or "")),
        )

    async def send_out(
        self, workspace_id: str, said_at: str
    ) -> WorkspaceHandle | Failure:
        """Take the kept mark off by your yes, unless it is newer than the yes."""
        marked = await self._mark(
            workspace_id,
            lambda r: replace(r, kept_here=r.kept_here and (r.kept_at or "") > said_at),
        )
        if marked is not None:
            return marked
        record = self._read(workspace_id)
        if isinstance(record, Failure) or record is None:
            return record or _unknown(workspace_id)
        return _with_marks(record)

    async def workspaces(self) -> tuple[WorkspaceInfo, ...] | Failure:
        """List every workspace, and every copy no create finished."""
        records = self._root / "records"
        ids = sorted(p.stem for p in records.glob("*.json")) if records.is_dir() else []
        listed: list[WorkspaceInfo] = []
        for workspace_id in ids:
            record = self._read(workspace_id)
            if isinstance(record, Failure):
                return record
            if record is not None:
                tip = await self._tip(record)
                if isinstance(tip, Failure):
                    return tip
                listed.append(_info(record, tip))
        copies = self._root / "copies"
        found = sorted(p.name for p in copies.iterdir()) if copies.is_dir() else []
        listed.extend(_unfinished(name) for name in found if name not in ids)
        return tuple(listed)

    # Create.

    async def _create(
        self, workspace_id: str, request: WorkspaceRequest, now: str
    ) -> WorkspaceHandle | Failure:
        repo = self._repos.get(request.repo)
        if repo is None:
            return _invalid(f"No repository is named {request.repo}.")
        accounts = await self._refresh(repo)
        if isinstance(accounts, Failure):
            return accounts
        if request.mode == "review":
            commits = await self._review_commits(workspace_id, request)
        else:
            commits = await self._code_commits(repo, request)
        if isinstance(commits, Failure):
            return commits
        base, head = commits
        rules = _rules_for(repo, request.mode)
        folder, scratch = self._folders(workspace_id)
        frozen = await self._frozen(repo, head, rules, folder, scratch)
        if isinstance(frozen, Failure):
            return frozen
        # The sync runs a project's build, and a fork's build is never run,
        # even behind the copy's wall: a review of a fork gets no venv.
        with_env = repo.rules.env == "uv" and (
            request.mode == "code" or request.head_is_own
        )
        inputs = await self._env_inputs(repo, base) if with_env else None
        if isinstance(inputs, Failure):
            return inputs
        made = await self._make_copy(workspace_id, repo, base, head)
        if made is None and inputs is not None:
            stamp = uv_env.stamp_of(inputs)
            made = await self._make_env(workspace_id, repo, base, head, frozen, stamp)
        if isinstance(made, Failure):
            return await self._undo_create(workspace_id, made)
        handle = WorkspaceHandle(
            workspace_id=workspace_id,
            repo=repo.name,
            folder=folder,
            scratch=scratch,
            branch=_branch(workspace_id),
            base=base,
            head=head,
            mode=request.mode,
            pull=request.pull,
            tainted=False,
            kept_here=request.kept_here,
            head_is_own=request.head_is_own,
            frozen=frozen,
            accounts=accounts,
        )
        record = _Record(
            workspace_id,
            request,
            handle,
            "ready",
            False,
            request.kept_here,
            now if request.kept_here else None,
            now,
            None,
            to_plain(rules),
        )
        # The record is written last: a copy with no record is never handed out.
        self._write(record)
        return handle

    async def _code_commits(
        self, repo: GitRepo, request: WorkspaceRequest
    ) -> tuple[str, str] | Failure:
        """Give a code copy's base and head: one commit of your branches."""
        if request.head is not None:
            return _invalid("A copy in code mode starts at its base, with no head.")
        base = await self._resolve_base(repo, request.base)
        return base if isinstance(base, Failure) else (base, base)

    async def _review_commits(
        self, workspace_id: str, request: WorkspaceRequest
    ) -> tuple[str, str] | Failure:
        """Give a review copy's base and head, from the pull request's fetch.

        The head must be the one fetched for this workspace, and the base a
        commit of the base branch fetched with it, so a review never starts
        from a commit the remote did not give for it.
        """
        stage = self._stage(request.repo)
        pulled = f"refs/lamplighter/pulls/{workspace_id}"
        fetched = await self._git.run(stage, ["rev-parse", "-q", "--verify", pulled])
        if isinstance(fetched, Failure):
            return fetched
        head = fetched.out.decode().strip()
        if fetched.code != 0 or request.head != head:
            return _invalid("The head is not the pull request's head fetched for it.")
        base = request.base
        if base is None or _HEX40.fullmatch(base) is None:
            return _invalid("A review's base is a commit of the fetched base branch.")
        remote = f"refs/lamplighter/remote/{workspace_id}"
        under = await self._git.run(
            stage, ["merge-base", "--is-ancestor", base, remote]
        )
        if isinstance(under, Failure):
            return under
        if under.code != 0:
            return _invalid(
                f"The base {base} is not a commit of the fetched base branch."
            )
        return base, head

    async def _refresh(self, repo: GitRepo) -> Mapping[str, str] | Failure:
        """Bring the repository's branches, as they are now, into its stage.

        It gives the account each was fetched with, for one on GitHub.
        """
        if repo.path is None:
            # The fetch takes the stage's lock itself.
            return await self._fetch(repo.name)
        async with held(self._stage_lock(repo.name)):
            failed = await self._refresh_from_folder(repo.name, repo.path)
        return {} if failed is None else failed

    async def _refresh_from_folder(self, name: str, path: str) -> None | Failure:
        stage = self._stage(name)
        if not os.path.isdir(stage):
            started = await make_stage(self._git, stage)
            if started is not None:
                return started
        fetched = await self._run(
            stage,
            "fetch",
            "-q",
            "--no-tags",
            "--prune",
            path,
            "+refs/heads/*:refs/source/heads/*",
            "+refs/remotes/*:refs/source/remotes/*",
        )
        return fetched if isinstance(fetched, Failure) else None

    async def _resolve_base(self, repo: GitRepo, base: str | None) -> str | Failure:
        stage = self._stage(repo.name)
        if base is None or _HEX40.fullmatch(base) is None:
            branch = repo.default_branch if base is None else base
            if branch is None:
                return await self._commit_of(repo, REMOTE_DEFAULT, "its default branch")
            return await self._branch_tip(repo, branch)
        # A commit must be one of your branches', never a snapshot of a copy.
        holders = await self._git.run(
            stage,
            ["for-each-ref", "--count=1", "--contains", base, repo.heads],
        )
        if isinstance(holders, Failure):
            return holders
        if holders.code != 0 or not holders.out.strip():
            return _invalid(f"The base {base} is not a commit of your branches.")
        return base

    async def _branch_tip(self, repo: GitRepo, branch: str) -> str | Failure:
        """Give the commit your branch is at, for a name that is only a branch's.

        A name such as `main~1` or `main^{tree}` is refused, so the base is
        always the tip of one of your branches and always a commit.
        """
        stage = self._stage(repo.name)
        valid = await self._git.run(stage, ["check-ref-format", "--branch", branch])
        if isinstance(valid, Failure):
            return valid
        if valid.code != 0 or valid.out.decode().strip() != branch:
            return _not_a_branch(repo, branch)
        return await self._commit_of(repo, f"{repo.heads}{branch}", branch)

    async def _commit_of(self, repo: GitRepo, ref: str, branch: str) -> str | Failure:
        # `branch` is what the branch at `ref` is called when it is not there.
        stage = self._stage(repo.name)
        commit = f"{ref}^{{commit}}"
        named = await self._git.run(stage, ["rev-parse", "-q", "--verify", commit])
        if isinstance(named, Failure):
            return named
        if named.code != 0:
            return _not_a_branch(repo, branch)
        return named.out.decode().strip()

    async def _frozen(
        self, repo: GitRepo, head: str, rules: TestRules, folder: str, scratch: str
    ) -> tuple[FrozenPath, ...] | Failure:
        entries = await self._entries(self._stage(repo.name), head, folders=True)
        if isinstance(entries, Failure):
            return entries
        problem = tree_problem(entries)
        if problem is not None:
            return _invalid(problem)
        frozen = frozen_set(entries, rules, folder, scratch)
        too_many = frozen_size_problem(frozen)
        if too_many is not None:
            return _invalid(too_many)
        return frozen

    async def _make_copy(
        self, workspace_id: str, repo: GitRepo, base: str, head: str
    ) -> None | Failure:
        folder, scratch = self._folders(workspace_id)
        copy_git = os.path.join(folder, ".git")
        Path(folder).mkdir(parents=True)
        for steps in (
            ("init", "-q", folder),
            ("config", "core.hooksPath", "/dev/null"),
            ("config", "core.fsmonitor", "false"),
            ("config", "user.name", _HARNESS[0]),
            ("config", "user.email", _HARNESS[1]),
            ("fetch", "-q", "--no-tags", self._stage(repo.name), head),
        ):
            ran = await self._run(copy_git, *steps)
            if isinstance(ran, Failure):
                return ran
        made = await self._make_scratch(workspace_id, copy_git)
        if isinstance(made, Failure):
            return made
        # The head's tree, which the save starts from, and the base, its
        # parent, where the save reads them: in the harness's own git
        # folder, which the agent's wall keeps as it is.
        save_git = os.path.join(scratch, SAVE_GIT)
        stage = self._stage(repo.name)
        fetched = await self._run(
            save_git, "fetch", "-q", "--no-tags", "--depth=1", stage, base, head
        )
        if isinstance(fetched, Failure):
            return fetched
        # The checkout writes every protected file, so its wall freezes none.
        checkout = self._walls(
            CopyWall(folder, scratch, (), self._marker(workspace_id))
        )
        command = (
            self._git_program,
            *OPTIONS,
            "checkout",
            "-q",
            "-b",
            _branch(workspace_id),
            head,
        )
        env = {**self._copy_env(scratch), "GIT_DIR": copy_git, "GIT_WORK_TREE": folder}
        ran = await checkout.run(_command(command, folder, env))
        return ended(ran, "The copy's checkout")

    async def _make_scratch(self, workspace_id: str, copy_git: str) -> None | Failure:
        _, scratch = self._folders(workspace_id)
        for name in ("home", "tmp", SNAPSHOT):
            Path(scratch, name).mkdir(parents=True)
        case = await self._git.run(copy_git, ["config", "--get", "core.ignorecase"])
        unicode = await self._git.run(
            copy_git, ["config", "--get", "core.precomposeunicode"]
        )
        if isinstance(case, Failure):
            return case
        if isinstance(unicode, Failure):
            return unicode
        _write_save_git(
            os.path.join(scratch, SAVE_GIT),
            case.out.decode().strip() or "false",
            unicode.out.decode().strip() or "false",
        )
        Path(self._marker(workspace_id)).touch()
        return None

    # The uv environment.

    async def _env_inputs(
        self, repo: GitRepo, base: str
    ) -> dict[str, bytes | None] | Failure:
        """Give the base's files that decide what a fill fetches, `uv.lock` first.

        Each is a file at the top of the base's tree, or None, and a base
        with no `uv.lock` is refused.
        """
        stage = self._stage(repo.name)
        args = ["ls-tree", "-z", "--full-tree", base, "--", *uv_env.INPUTS]
        listed = await self._run(stage, *args)
        if isinstance(listed, Failure):
            return listed
        files = {
            e.path: e.sha
            for e in _tree_entries(listed.out)
            if e.mode in ("100644", "100755")
        }
        if uv_env.LOCK not in files:
            return _invalid("The repository's env is uv and its base has no uv.lock.")
        blobs = await self._blobs(stage, list(files.values()))
        if isinstance(blobs, Failure):
            return blobs
        return {
            name: blobs[files[name]] if name in files else None
            for name in uv_env.INPUTS
        }

    async def _make_env(
        self,
        workspace_id: str,
        repo: GitRepo,
        base: str,
        head: str,
        frozen: tuple[FrozenPath, ...],
        stamp: str,
    ) -> Failure | None:
        """Sync the copy's venv offline, behind its wall, from a clone of the cache.

        The cache is filled from the base. The sync reads the head's own
        lock in the copy, behind its wall.
        """
        _, scratch = self._folders(workspace_id)
        cache = str(self._root / "cache" / folder_name(repo.name))
        into = os.path.join(scratch, "uv-cache")
        # Its own lock, so no fill changes the cache while it is copied and
        # two creates never fill it at once, while saves and discards of the
        # repository's other copies, which take the stage's lock, go on.
        async with held(cache_lock(cache)):
            ready = None
            if not uv_env.holds(cache, stamp):
                ready = await self._fill(repo, base, cache, stamp)
            if ready is None:
                ready = await clone(cache, into, _SOURCE)
        if ready is not None:
            return ready
        synced = await self._sync(workspace_id, frozen, into)
        removed = self._set_aside_and_remove(into, f"uv-cache-{workspace_id}")
        if synced is not None and head != base:
            # A review's sync builds the pull request's project from its own
            # files, which may ask for packages the cache filled from the
            # base lacks, or not build at all: a refill would not help. The
            # cache is right for the base, so it is kept; the copy goes on
            # with no venv, and the tests' own sync says they could not run.
            if not remove_tree(os.path.join(scratch, VENV)):
                return _unavailable("The copy's venv could not be removed.")
        elif synced is not None:
            async with held(cache_lock(cache)):
                uv_env.forget(cache)
            return replace(
                synced, message=f"{synced.message} The cache is filled again next time."
            )
        return removed or await self._keep_out_of_saves(repo, head, workspace_id)

    async def _sync(
        self, workspace_id: str, frozen: tuple[FrozenPath, ...], cache: str
    ) -> Failure | None:
        folder, scratch = self._folders(workspace_id)
        # The sync writes the venv, which every other wall of the copy freezes.
        venv = FrozenPath("folder", os.path.join(scratch, VENV))
        sync_wall = self._walls(
            CopyWall(
                folder,
                scratch,
                tuple(rule for rule in frozen if rule != venv),
                self._marker(workspace_id),
            )
        )
        command = sync_command(self._uv, folder, cache, self._copy_env(scratch))
        return ended(await sync_wall.run(command), "The sync of the copy's venv")

    async def _keep_out_of_saves(
        self, repo: GitRepo, head: str, workspace_id: str
    ) -> Failure | None:
        """Leave out of every save what the sync wrote in the copy.

        An editable install by setuptools writes `<name>.egg-info` beside
        the code. The agent did not write it, so no snapshot holds it. The
        save's own git folder is frozen, so the agent cannot change the list.
        """
        entries = await self._entries(self._stage(repo.name), head, folders=True)
        if isinstance(entries, Failure):
            return entries
        folder, scratch = self._folders(workspace_id)
        made = uv_env.made_in(folder, (entry.path for entry in entries))
        info = Path(scratch, SAVE_GIT, "info")
        info.mkdir(exist_ok=True)
        (info / "exclude").write_text(uv_env.exclude_lines(made), encoding="utf-8")
        return None

    async def _fill(
        self, repo: GitRepo, base: str, cache: str, stamp: str
    ) -> Failure | None:
        """Fill the cache from an export of the base, outside every wall."""
        place = str(self._root / "checks" / f"fill-{folder_name(repo.name)}")
        if not remove_tree(place):
            return _unavailable(f"The folder {place} could not be removed.")
        tree = os.path.join(place, "tree")
        Path(tree).mkdir(parents=True)
        entries = await self._entries(self._stage(repo.name), base, folders=False)
        if isinstance(entries, Failure):
            return entries
        written = await self._write_entries(self._stage(repo.name), entries, tree)
        filled = written or await uv_env.fill(self._uv, tree, cache, stamp, self._path)
        if not remove_tree(place):
            return filled or _unavailable(f"The folder {place} could not be removed.")
        return filled

    # Save.

    async def _save(self, record: _Record, now: str) -> _Save | Failure:
        handle = record.handle
        snap = os.path.join(handle.scratch, SNAPSHOT)
        date = f"@{int(_seconds(now))} +0000"
        env = {
            **self._copy_env(handle.scratch),
            "GIT": self._git_program,
            "SNAP": snap,
            "GIT_DIR": os.path.join(handle.scratch, SAVE_GIT),
            "GIT_WORK_TREE": handle.folder,
            "GIT_OBJECT_DIRECTORY": os.path.join(snap, "objects"),
            "GIT_ALTERNATE_OBJECT_DIRECTORIES": os.path.join(
                handle.scratch, SAVE_GIT, "objects"
            ),
            "GIT_INDEX_FILE": os.path.join(snap, "index"),
            "GIT_ATTR_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": _HARNESS[0],
            "GIT_AUTHOR_EMAIL": _HARNESS[1],
            "GIT_COMMITTER_NAME": _HARNESS[0],
            "GIT_COMMITTER_EMAIL": _HARNESS[1],
        }
        argv = ("/bin/bash", "-c", _SAVE_SCRIPT, "save", handle.head, handle.base, date)
        ran = await self._save_wall(record).run(_command(argv, handle.folder, env))
        failed = ended(ran, "The save")
        if failed is not None:
            return failed
        return await self._take_in(record, snap)

    async def _take_in(self, record: _Record, snap: str) -> _Save | Failure:
        commit = read_regular(snap, "commit", _MOST_COMMIT_BYTES)
        pack = read_regular(snap, "pack", _MOST_PACK_BYTES)
        if isinstance(pack, Unread):
            if pack.size is not None:
                size, cap = _megabytes(pack.size), _megabytes(_MOST_PACK_BYTES)
                return _Save(
                    None, f"The snapshot is {size} MB, over the cap of {cap} MB."
                )
            return _Save(None, f"The snapshot could not be read: {pack.reason}")
        if isinstance(commit, Unread):
            return _Save(None, f"The snapshot could not be read: {commit.reason}")
        named = commit.decode("ascii", "replace")
        if _HEX40.fullmatch(named.removesuffix("\n")) is None or not named.endswith(
            "\n"
        ):
            return _Save(None, "The snapshot's commit file does not name a commit.")
        handle = record.handle
        stage = self._stage(handle.repo)
        async with held(self._stage_lock(handle.repo)):
            return await self._check_in(stage, handle, named.strip(), pack)

    async def _check_in(
        self, stage: str, handle: WorkspaceHandle, commit: str, pack: bytes
    ) -> _Save | Failure:
        taken = await self._git.run(
            stage, ["index-pack", "--stdin", "--fix-thin", "--strict"], pack
        )
        if isinstance(taken, Failure):
            return taken
        if taken.code != 0:
            line = taken.error_line()
            return _Save(None, f"The snapshot's objects were refused by git: {line}.")
        parents = await self._git.run(
            stage, ["rev-list", "--parents", "-n", "1", f"{commit}^{{commit}}"]
        )
        if isinstance(parents, Failure):
            return parents
        if parents.code != 0 or parents.out.decode().split() != [commit, handle.base]:
            return _Save(None, "The snapshot is not one commit on the base.")
        entries = await self._entries(stage, commit, folders=True)
        if isinstance(entries, Failure):
            return entries
        problem = tree_problem(entries)
        ref = f"refs/heads/{handle.branch}"
        if problem is not None:
            ref = f"refs/lamplighter/refused/{handle.workspace_id}"
        # The ref is set under the stage's lock, so no gc can drop the objects
        # between the pack's arrival and here.
        moved = await self._run(stage, "update-ref", ref, commit)
        if isinstance(moved, Failure):
            return moved
        return _Save(None, problem) if problem is not None else _Save(commit, None)

    # The change from the base.

    async def _change(self, repo: str, base: str, commit: str) -> Snapshot | Failure:
        stage = self._stage(repo)
        raw = await self._git.run(
            stage, ["diff", "--raw", "-z", "--no-abbrev", *_DIFF, base, commit]
        )
        counts = await self._git.run(
            stage, ["diff", "--numstat", "-z", *_DIFF, base, commit]
        )
        patch = await self._git.run(stage, ["diff", "-p", *_DIFF, base, commit])
        tree = await self._git.run(stage, ["rev-parse", f"{commit}^{{tree}}"])
        for result in (raw, counts, patch, tree):
            if isinstance(result, Failure):
                return result
            if result.code != 0:
                return _unavailable(f"git diff failed: {result.error_line()}")
        assert not isinstance(raw, Failure) and not isinstance(counts, Failure)
        assert not isinstance(patch, Failure) and not isinstance(tree, Failure)
        changes = _raw_changes(raw.out)
        sizes = await self._sizes(stage, [sha for _, _, sha, _ in changes])
        if isinstance(sizes, Failure):
            return sizes
        lines = _numstat(counts.out)
        ordered = sorted(changes, key=lambda c: c[0].encode())
        files = tuple(
            ChangedFile(
                path=path,
                status=status,
                added=lines[path][0],
                removed=lines[path][1],
                size=0 if status == "deleted" else sizes[sha],
            )
            for path, status, sha, _ in ordered
        )
        not_plain = await self._not_plain_python(stage, ordered)
        if isinstance(not_plain, Failure):
            return not_plain
        text, cut = _cut(patch.out)
        return Snapshot(
            commit=commit,
            tree=tree.out.decode().strip(),
            files=files,
            added=sum(f.added or 0 for f in files),
            removed=sum(f.removed or 0 for f in files),
            diff_text=text,
            diff_cut=cut,
            problem=None,
            not_plain_python=not_plain,
        )

    async def _not_plain_python(
        self, stage: str, changes: Sequence[tuple[str, ChangeStatus, str, str]]
    ) -> tuple[str, ...] | Failure:
        """Give the Python files added or changed that are links or not plain Python."""
        python = [
            (path, sha, mode)
            for path, status, sha, mode in changes
            if status != "deleted" and is_python_path(path)
        ]
        blobs = await self._blobs(stage, [sha for _, sha, _ in python])
        if isinstance(blobs, Failure):
            return blobs
        return tuple(
            path
            for path, sha, mode in python
            if mode == LINK_MODE or not is_plain_python(blobs[sha])
        )

    async def _sizes(self, stage: str, shas: Sequence[str]) -> dict[str, int] | Failure:
        wanted = sorted({sha for sha in shas if sha != _ZERO})
        if not wanted:
            return {}
        asked = "".join(f"{sha}\n" for sha in wanted).encode()
        listed = await self._git.run(stage, ["cat-file", "--batch-check"], asked)
        if isinstance(listed, Failure):
            return listed
        sizes: dict[str, int] = {}
        for line in listed.out.decode().splitlines():
            sha, _, size = line.split(" ")
            sizes[sha] = int(size)
        return sizes

    async def _tip(self, record: _Record) -> str | None | Failure:
        """Give the commit the stage's branch of the workspace is at, if any."""
        if record.state != "ready":
            return None
        ref = f"refs/heads/{record.handle.branch}"
        found = await self._git.run(
            self._stage(record.handle.repo), ["rev-parse", "-q", "--verify", ref]
        )
        if isinstance(found, Failure):
            return found
        return found.out.decode().strip() if found.code == 0 else None

    # Export.

    async def _is_commit(self, repo: str, commit: str) -> bool:
        found = await self._git.run(self._stage(repo), ["cat-file", "-t", commit])
        return not isinstance(found, Failure) and found.out.strip() == b"commit"

    async def _entries(
        self, stage: str, commit: str, *, folders: bool
    ) -> list[TreeEntry] | Failure:
        args = [
            "ls-tree",
            "-r",
            "-z",
            "--full-tree",
            *(["-t"] if folders else []),
            commit,
        ]
        listed = await self._git.run(stage, args)
        if isinstance(listed, Failure):
            return listed
        if listed.code != 0:
            return _unavailable(f"git ls-tree failed: {listed.error_line()}")
        entries = _tree_entries(listed.out)
        links = [e for e in entries if e.mode == LINK_MODE]
        targets = await self._blobs(stage, [e.sha for e in links])
        if isinstance(targets, Failure):
            return targets
        return [
            replace(e, target=_text(targets[e.sha])) if e.mode == LINK_MODE else e
            for e in entries
        ]

    async def _write_entries(
        self, stage: str, entries: Sequence[TreeEntry], dest: str
    ) -> Failure | None:
        blobs = await self._blobs(stage, [entry.sha for entry in entries])
        if isinstance(blobs, Failure):
            return blobs
        try:
            _write_tree(dest, entries, blobs)
        except OSError as error:
            # A folder of yours can fill the disk, or change while it is written.
            return _unavailable(f"The export into {dest} stopped: {error.strerror}.")
        return None

    async def _blobs(
        self, stage: str, shas: Sequence[str]
    ) -> dict[str, bytes] | Failure:
        wanted = sorted(set(shas))
        if not wanted:
            return {}
        asked = "".join(f"{sha}\n" for sha in wanted).encode()
        read = await self._git.run(stage, ["cat-file", "--batch"], asked)
        if isinstance(read, Failure):
            return read
        if read.code != 0:
            return _unavailable(f"git cat-file failed: {read.error_line()}")
        return _batch(read.out)

    # Discard and the marks.

    async def _finish_discard(self, record: _Record) -> None | Failure:
        workspace_id, repo = record.workspace_id, record.handle.repo
        stage = self._stage(repo)
        refs = "".join(
            f"delete {ref}\n"
            for ref in (
                f"refs/heads/{_branch(workspace_id)}",
                f"refs/lamplighter/refused/{workspace_id}",
                f"refs/lamplighter/pulls/{workspace_id}",
                f"refs/lamplighter/remote/{workspace_id}",
                f"refs/lamplighter/push/{workspace_id}",
            )
        )
        async with held(self._stage_lock(repo)):
            deleted = await self._run(
                stage, "update-ref", "--stdin", stdin=refs.encode()
            )
        if isinstance(deleted, Failure):
            return deleted
        removed = self._remove_copy_folders(workspace_id)
        if removed is not None:
            return removed
        # Git's own grace for loose objects: a save taken in and not yet
        # named, or a push's commit, must not vanish. The stage runs no gc
        # of its own, so this one is the only one.
        async with held(self._stage_lock(repo)):
            cleaned = await self._run(stage, "gc", "--quiet")
        if isinstance(cleaned, Failure):
            return cleaned
        return None

    async def _undo_create(self, workspace_id: str, made: Failure) -> Failure:
        """Remove what a create that failed made, once its processes are ended.

        The folders left show as unfinished, and the next create removes
        them before it starts. While processes may still run, they stay,
        so that create, and each start of the service, ends them again.
        """
        left = await self._end_left(workspace_id)
        if left is not None:
            return replace(made, message=f"{made.message} {left.message}")
        self._remove_folders(workspace_id)
        return made

    async def _end_left(self, workspace_id: str) -> None | Failure:
        marker = self._marker(workspace_id)
        # The marker is made before the wall's first command, so with no
        # marker no wall was ever up, or a discard took it down.
        if not os.path.lexists(marker):
            return None
        return await self._processes.end(marker)

    async def _mark(
        self, workspace_id: str, marked: Callable[[_Record], _Record]
    ) -> None | Failure:
        if self._read(workspace_id) is None:
            return _unknown(workspace_id)
        async with held(self._lock_of(workspace_id)):
            record = self._read(workspace_id)
            if isinstance(record, Failure) or record is None:
                return record or _unknown(workspace_id)
            if marked(record) != record:
                self._write(marked(record))
        return None

    # Places, records and git.

    def _make_folders(self) -> None:
        make_root(str(self._root))
        folders = ("records", "copies", "scratch", "walls", "cache")
        for name in (*folders, "home-git"):
            (self._root / name).mkdir(exist_ok=True)

    def _folders(self, workspace_id: str) -> tuple[str, str]:
        return (
            str(self._root / "copies" / workspace_id),
            str(self._root / "scratch" / workspace_id),
        )

    def _marker(self, workspace_id: str) -> str:
        return str(self._root / "walls" / workspace_id)

    def _stage(self, repo: str) -> str:
        return stage_path(str(self._root), repo)

    # A workspace's lock is always taken before its stage's, never the other
    # way, so two writers cannot each hold one and wait for the other.
    def _stage_lock(self, repo: str) -> str:
        return stage_lock(str(self._root), repo)

    def _lock_of(self, workspace_id: str) -> str:
        return str(self._root / "records" / f"{workspace_id}.lock")

    def _remove_folders(self, workspace_id: str) -> Failure | None:
        removed = self._remove_copy_folders(workspace_id)
        if removed is None:
            self._remove_wall_files(workspace_id)
        return removed

    def _remove_copy_folders(self, workspace_id: str) -> Failure | None:
        for kind, place in zip(
            ("copy", "scratch"), self._folders(workspace_id), strict=True
        ):
            removed = self._set_aside_and_remove(place, f"{kind}-{workspace_id}")
            if removed is not None:
                return removed
        return None

    def _remove_wall_files(self, workspace_id: str) -> None:
        # The profiles a wall wrote beside the marker, then the marker.
        walls = self._root / "walls"
        for path in [*walls.glob(f"{workspace_id}.*"), walls / workspace_id]:
            path.unlink(missing_ok=True)

    def _set_aside_and_remove(self, place: str, name: str) -> Failure | None:
        """Move a folder of the copy out of every wall's reach, then remove it.

        A wall's rules name paths, so a process the agent left running in
        the copy can write nothing in the folder once it has moved. It
        cannot swap a link in for a folder while the removal walks it.
        """
        (self._root / "removing").mkdir(exist_ok=True)
        aside = str(self._root / "removing" / name)
        # What an earlier removal that was cut off left.
        if not remove_tree(aside):
            return _unavailable(f"The folder {aside} could not be removed.")
        if os.path.lexists(place):
            os.rename(place, aside)
        if not remove_tree(aside):
            return _unavailable(f"The folder {place} could not be removed.")
        return None

    def _save_wall(self, record: _Record) -> Executor:
        """Give the wall a save runs behind: the copy's, but for the pack's folder.

        Every other command in the copy has that folder frozen, so nothing
        the agent left running can change a pack after the save wrote it.
        """
        found = self._executors.get(record.workspace_id)
        if found is None:
            handle = record.handle
            pack_folder = FrozenPath("folder", os.path.join(handle.scratch, SNAPSHOT))
            wall = CopyWall(
                handle.folder,
                handle.scratch,
                tuple(rule for rule in handle.frozen if rule != pack_folder),
                self._marker(record.workspace_id),
            )
            found = self._executors[record.workspace_id] = self._walls(wall)
        return found

    def _copy_env(self, scratch: str) -> dict[str, str]:
        return {
            "PATH": self._path,
            "HOME": os.path.join(scratch, "home"),
            "TMPDIR": os.path.join(scratch, "tmp"),
            "LC_ALL": "C",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_TERMINAL_PROMPT": "0",
            # uv in the copy uses only the venv the sync made, and never
            # reaches the network or a cache.
            "UV_PROJECT_ENVIRONMENT": os.path.join(scratch, VENV),
            "UV_OFFLINE": "1",
            "UV_NO_CACHE": "1",
            "UV_PYTHON_DOWNLOADS": "never",
        }

    def _read(self, workspace_id: str) -> _Record | None | Failure:
        path = self._root / "records" / f"{workspace_id}.json"
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        try:
            return _record_of(json.loads(text))
        except (ValueError, KeyError, TypeError):
            return _unavailable(
                f"The record of workspace {workspace_id} cannot be read."
            )

    def _write(self, record: _Record) -> None:
        records = self._root / "records"
        path = records / f"{record.workspace_id}.json"
        part = records / f"{record.workspace_id}.json.part"
        data = json.dumps(_record_json(record), sort_keys=True).encode()
        # A new file and a rename, each made durable, so a kill leaves the
        # old record or the new one and never half of one.
        write_durably(str(part), data)
        os.replace(part, path)
        sync_folder(str(records))

    async def _run(
        self, git_dir: str, *args: str, stdin: bytes | None = None
    ) -> ProcessEnd | Failure:
        """Run the stage's git, and give `unavailable` for a non-zero exit."""
        ran = await self._git.run(git_dir, args, stdin)
        if isinstance(ran, Failure) or ran.code == 0:
            return ran
        return _unavailable(f"git {args[0]} failed: {ran.error_line()}")


def _branch(workspace_id: str) -> str:
    return f"lamplighter/{workspace_id}"


def _command(argv: Sequence[str], cwd: str, env: Mapping[str, str]) -> Command:
    return Command(
        argv=tuple(argv),
        cwd=cwd,
        env=env,
        profile="workspace_write",
        wall_ms=_SAVE_MS,
        capture_bytes=_CAPTURE,
    )


def _megabytes(size: int) -> int:
    # Up, so a pack just over the cap never reads as the cap itself.
    return math.ceil(size / (1024 * 1024))


def _seconds(now: str) -> float:
    return datetime.fromisoformat(now).timestamp()


def _is_empty_folder(dest: str) -> bool:
    try:
        return os.path.isdir(dest) and not os.path.islink(dest) and not os.listdir(dest)
    except OSError:
        return False


def _write_save_git(folder: str, ignorecase: str, precompose: str) -> None:
    """Write the save's own git folder: no hook, no monitor, no attribute file."""
    for part in ("refs", "objects"):
        Path(folder, part).mkdir(parents=True)
    Path(folder, "HEAD").write_text("ref: refs/heads/save\n")
    Path(folder, "config").write_text(
        "[core]\n"
        "\trepositoryformatversion = 0\n"
        "\tbare = false\n"
        "\thooksPath = /dev/null\n"
        "\tfsmonitor = false\n"
        "\tattributesFile = /dev/null\n"
        "\texcludesFile = /dev/null\n"
        f"\tignorecase = {ignorecase}\n"
        f"\tprecomposeunicode = {precompose}\n"
    )


def _text(data: bytes) -> str:
    # Every byte is kept, so a path that is not UTF-8 is still checked.
    return data.decode("utf-8", "surrogateescape")


def _tree_entries(listed: bytes) -> list[TreeEntry]:
    entries: list[TreeEntry] = []
    for item in listed.split(b"\0"):
        if not item:
            continue
        info, path = item.split(b"\t", 1)
        mode, kind, sha = info.decode().split(" ")
        entries.append(TreeEntry(mode, kind, sha, _text(path)))  # pyright: ignore[reportArgumentType]
    return entries


def _batch(read: bytes) -> dict[str, bytes]:
    """Split the output of `cat-file --batch` into each object's bytes."""
    found: dict[str, bytes] = {}
    at = 0
    while at < len(read):
        end = read.index(b"\n", at)
        sha, _, size = read[at:end].decode().split(" ")
        start = end + 1
        found[sha] = read[start : start + int(size)]
        at = start + int(size) + 1
    return found


def _raw_changes(raw: bytes) -> list[tuple[str, ChangeStatus, str, str]]:
    """Give each path `diff --raw -z` lists, its status, its new blob and mode."""
    parts = raw.split(b"\0")
    changes: list[tuple[str, ChangeStatus, str, str]] = []
    for at in range(0, len(parts) - 1, 2):
        fields = parts[at].decode().lstrip(":").split(" ")
        status = _STATUS[fields[4][0]]
        changes.append((_text(parts[at + 1]), status, fields[3], fields[1]))
    return changes


def _numstat(counts: bytes) -> dict[str, tuple[int | None, int | None]]:
    lines: dict[str, tuple[int | None, int | None]] = {}
    for item in counts.split(b"\0"):
        if not item:
            continue
        added, removed, path = item.split(b"\t", 2)
        # A binary file has `-` for both counts.
        lines[_text(path)] = (
            None if added == b"-" else int(added),
            None if removed == b"-" else int(removed),
        )
    return lines


def _rules_for(repo: GitRepo, mode: WorkspaceMode) -> TestRules:
    """Give the rules a copy is made under: a review's protect nothing."""
    return review_rules(repo.rules) if mode == "review" else repo.rules


def _cut(patch: bytes) -> tuple[str, bool]:
    text = patch.decode("utf-8", "replace")
    raw = text.encode()
    if len(raw) <= _MOST_DIFF_BYTES:
        return text, False
    return raw[:_MOST_DIFF_BYTES].decode("utf-8", "ignore"), True


def _exported(
    snapshot: Sequence[TreeEntry], base: Sequence[TreeEntry], rules: TestRules
) -> list[TreeEntry]:
    """Choose the entries an export writes, as the port's docstring says."""
    protected = protected_paths(rules)

    def kept(path: str) -> bool:
        name = path.split("/")[-1]
        guarded = any(is_under(path, p) for p in protected)
        return guarded or is_runner_name(name, rules.runner_files)

    # A path where a protected path's folder is, or a folder of a file
    # kept from the base, would take that file's place. A path inside a
    # file kept from the base would make that file's path a folder.
    taken = [*protected, *(e.path for e in base if kept(e.path))]

    def in_the_way(path: str) -> bool:
        return any(is_above(path, p) or is_above(p, path) for p in taken)

    return [
        *(e for e in snapshot if not kept(e.path) and not in_the_way(e.path)),
        *(e for e in base if kept(e.path)),
    ]


def _write_tree(
    dest: str, entries: Sequence[TreeEntry], blobs: Mapping[str, bytes]
) -> None:
    """Write each entry under `dest`, never through a link, the links last."""
    files = [e for e in entries if e.mode != LINK_MODE]
    links = [e for e in entries if e.mode == LINK_MODE]
    for entry in [*files, *links]:
        *folders, name = entry.path.split("/")
        at = os.open(dest, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            for folder in folders:
                with contextlib.suppress(FileExistsError):
                    os.mkdir(folder, 0o755, dir_fd=at)
                inner = os.open(
                    folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=at
                )
                os.close(at)
                at = inner
            if entry.mode == LINK_MODE:
                os.symlink(_text(blobs[entry.sha]), name, dir_fd=at)
            else:
                _write_file(at, name, blobs[entry.sha], entry.mode)
        finally:
            os.close(at)


def _write_file(folder: int, name: str, data: bytes, mode: str) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    descriptor = os.open(name, flags, 0o600, dir_fd=folder)
    with open(descriptor, "wb") as written:
        written.write(data)
        # The mode is set after, so the umask cannot change it.
        os.fchmod(written.fileno(), 0o755 if mode == "100755" else 0o644)


def _with_marks(record: _Record) -> WorkspaceHandle:
    return replace(record.handle, tainted=record.tainted, kept_here=record.kept_here)


def _info(record: _Record, tip: str | None) -> WorkspaceInfo:
    discarded = record.state == "discarded"
    return WorkspaceInfo(
        workspace_id=record.workspace_id,
        repo=record.request.repo,
        state="discarded" if discarded else "ready",
        base=record.handle.base,
        branch_tip=tip,
        created_at=record.created_at,
        tainted=record.tainted,
        kept_here=record.kept_here,
        job=record.request.job,
        request=record.request,
    )


def _unfinished(workspace_id: str) -> WorkspaceInfo:
    return WorkspaceInfo(
        workspace_id=workspace_id,
        repo="",
        state="unfinished",
        base=None,
        branch_tip=None,
        created_at=None,
        tainted=False,
        kept_here=False,
        job=None,
        request=None,
    )


def _record_json(record: _Record) -> dict[str, object]:
    handle = asdict(record.handle)
    # The frozen set is kept beside the handle as pairs, which read back as
    # they were written.
    del handle["frozen"]
    return {
        "v": _RECORD_VERSION,
        "workspace_id": record.workspace_id,
        "request": asdict(record.request),
        "handle": handle,
        "state": record.state,
        "tainted": record.tainted,
        "kept_here": record.kept_here,
        "kept_at": record.kept_at,
        "job": record.request.job,
        "created_at": record.created_at,
        "last_save": None if record.last_save is None else asdict(record.last_save),
        "frozen": [[rule.how, rule.path] for rule in record.handle.frozen],
        "rules": record.rules,
    }


def _record_of(data: dict[str, object]) -> _Record:
    if data["v"] == 2:
        data = _from_version_2(data)
    if data["v"] != _RECORD_VERSION or data["state"] not in ("ready", "discarded"):
        raise ValueError("not a record this adapter wrote")
    last = data["last_save"]
    frozen = tuple(FrozenPath(how, path) for how, path in data["frozen"])  # pyright: ignore
    return _Record(
        workspace_id=str(data["workspace_id"]),
        request=WorkspaceRequest(**data["request"]),  # pyright: ignore
        handle=WorkspaceHandle(**data["handle"], frozen=frozen),  # pyright: ignore
        state=str(data["state"]),
        tainted=data["tainted"] is True,
        kept_here=data["kept_here"] is True,
        kept_at=data.get("kept_at"),  # pyright: ignore
        created_at=str(data["created_at"]),
        last_save=None if last is None else _Save(**last),  # pyright: ignore
        rules=data["rules"],  # pyright: ignore
    )


def _from_version_2(data: dict[str, object]) -> dict[str, object]:
    named: dict[str, object] = {"v": _RECORD_VERSION}
    for part in ("request", "handle"):
        inner = dict(cast(dict[str, object], data[part]))
        inner["kept_here"] = inner.pop("private")
        named[part] = inner
    return {**data, **named, "kept_here": data["private"]}


def _refused(problem: str) -> Snapshot:
    return Snapshot(None, None, (), 0, 0, "", False, problem, ())


def _unknown(workspace_id: str) -> Failure:
    return _conflict(f"Workspace {workspace_id} was not made by the harness.")


def _conflict(message: str) -> Failure:
    return Failure(kind="conflict", effect="none", message=message, source=_SOURCE)


def _not_a_branch(repo: GitRepo, branch: str) -> Failure:
    return _invalid(f"The base {branch} is not a branch of {repo.name}.")


def _invalid(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=_SOURCE)


def _unavailable(message: str) -> Failure:
    return Failure(kind="unavailable", effect="none", message=message, source=_SOURCE)

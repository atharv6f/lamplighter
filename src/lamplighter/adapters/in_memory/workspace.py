"""A workspace port with made-up repositories kept in memory, for tests.

Each copy is a real folder, so tools can work in it, but a repository and
each snapshot are dicts from a path to a file, and nothing runs git.
"""

import difflib
import hashlib
import os
import shutil
import stat
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from lamplighter.adapters.in_memory.made_up_stage import MadeUpFiles, MadeUpStage
from lamplighter.ports import (
    LINK_MODE,
    NOTES_FOLDER,
    ChangedFile,
    ChangeStatus,
    Failure,
    Snapshot,
    TestRules,
    TreeEntry,
    WorkspaceHandle,
    WorkspaceInfo,
    WorkspaceRequest,
    folders_of,
    frozen_set,
    is_above,
    is_plain_python,
    is_python_path,
    is_runner_name,
    is_under,
    name_key,
    protected_paths,
    review_rules,
    tree_problem,
)

_SOURCE = "InMemoryWorkspace"
_FILE_MODE = "100644"
_RUN_MODE = "100755"
# As the git adapter cuts a diff's text.
_MOST_DIFF_BYTES = 4 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class MadeUpRepo:
    """A made-up source repository: each branch's files, as a path to its bytes."""

    branches: Mapping[str, Mapping[str, bytes]]
    default_branch: str = "main"


@dataclass(slots=True)
class _Record:
    request: WorkspaceRequest
    handle: WorkspaceHandle
    created_at: str
    discarded: bool = False
    tainted: bool = False
    kept_here: bool = False
    kept_at: str | None = None
    last_save: str | None = None
    last_problem: str | None = None
    saved: bool = False


class InMemoryWorkspace:
    """Copies of made-up repositories in folders under `root`. Satisfies Workspace.

    A commit is named by the hash of its files, so two equal trees are one
    commit, and a repository's only commits are its branches' tips. Nothing
    it does can reach a remote: it has none.
    """

    def __init__(
        self,
        root: Path,
        repos: Mapping[str, MadeUpRepo],
        rules: Mapping[str, TestRules],
        stage: MadeUpStage | None = None,
    ) -> None:
        """Keep copies under `root`, of the made-up `repos` by their names.

        `rules` are each repository's test rules, by its name, as the
        settings give them, and give a copy its frozen set. `stage` holds
        the pull requests a fake remote fetched, the only heads a review's
        copy is made at.
        """
        self._root = root
        self._repos = repos
        self._rules = rules
        self._stage = MadeUpStage() if stage is None else stage
        self._records: dict[str, _Record] = {}
        # The ids whose wall is up, each id whose processes were ended, and
        # what the next end gives, so a test can see the ends and make one
        # fail.
        self.walls_up: set[str] = set()
        self.processes_ended: list[str] = []
        self.end_failure: Failure | None = None
        self._commits: dict[str, MadeUpFiles] = {}
        for repo in repos.values():
            for files in repo.branches.values():
                self._commits[commit_of_save(_plain(files))] = _plain(files)

    async def create(
        self, workspace_id: str, request: WorkspaceRequest, now: str
    ) -> WorkspaceHandle | Failure:
        """Make the copy, or give the one this id already names."""
        record = self._records.get(workspace_id)
        if record is not None:
            if record.discarded:
                return _conflict(f"Workspace {workspace_id} was discarded.")
            if record.request != request:
                return _conflict(f"Workspace {workspace_id} has another request.")
            return self._handle(record)
        repo = self._repos.get(request.repo)
        if repo is None:
            return _invalid(f"No repository is named {request.repo}.")
        if request.mode == "review":
            commits = self._review_commits(workspace_id, request)
        else:
            commits = self._code_commits(repo, request)
        if isinstance(commits, Failure):
            return commits
        base, head = commits
        rules = self._rules[request.repo]
        folder, scratch = self._folders(workspace_id)
        # A copy a create left unfinished: the new copy would take in what
        # its commands left running.
        ended = await self.end_processes(workspace_id)
        if ended is not None:
            return ended
        self.walls_up.add(workspace_id)
        for place in (folder, scratch):
            shutil.rmtree(place, ignore_errors=True)
        _write_files(folder, self._commits[head])
        scratch.mkdir(parents=True)
        handle = WorkspaceHandle(
            workspace_id=workspace_id,
            repo=request.repo,
            folder=str(folder),
            scratch=str(scratch),
            branch=f"lamplighter/{workspace_id}",
            base=base,
            head=head,
            mode=request.mode,
            pull=request.pull,
            tainted=False,
            kept_here=request.kept_here,
            head_is_own=request.head_is_own,
            frozen=frozen_set(
                _entries(self._commits[head]),
                rules if request.mode == "code" else review_rules(rules),
                str(folder),
                str(scratch),
            ),
        )
        made = _Record(
            request,
            handle,
            now,
            kept_here=request.kept_here,
            kept_at=now if request.kept_here else None,
        )
        self._records[workspace_id] = made
        return self._handle(made)

    async def diff(self, workspace_id: str, now: str) -> Snapshot | Failure:
        """Read the copy's files as a snapshot, and give its change from the base."""
        del now
        record = self._records.get(workspace_id)
        if record is None or record.discarded:
            return _conflict(f"Workspace {workspace_id} is not ready.")
        files = _read_files(Path(record.handle.folder))
        record.saved = True
        problem = tree_problem(_entries(files))
        if problem is not None:
            record.last_problem = problem
            return _refused(problem)
        commit = commit_of_save(files)
        self._commits[commit] = files
        self._stage.saves[(record.handle.repo, commit)] = files
        record.last_save, record.last_problem = commit, None
        return _change(self._commits[record.handle.base], files, commit)

    async def newest(self, workspace_id: str) -> Snapshot | None | Failure:
        """Give the outcome of the newest save, without saving."""
        record = self._records.get(workspace_id)
        if record is None:
            return _conflict(f"Workspace {workspace_id} was not made by the harness.")
        if not record.saved:
            return None
        if record.last_problem is not None or record.last_save is None:
            return _refused(record.last_problem or "The copy was not saved.")
        base = self._commits[record.handle.base]
        return _change(base, self._commits[record.last_save], record.last_save)

    async def base_entries(self, workspace_id: str) -> tuple[TreeEntry, ...] | Failure:
        """Give the entries of the copy's base tree, less its folders."""
        record = self._records.get(workspace_id)
        if record is None:
            return _conflict(f"Workspace {workspace_id} was not made by the harness.")
        if record.discarded:
            return _conflict(f"Workspace {workspace_id} was discarded.")
        entries = _entries(self._commits[record.handle.base])
        return tuple(entry for entry in entries if entry.kind != "tree")

    async def export(
        self, workspace_id: str, commit: str, dest: str, rules: TestRules
    ) -> None | Failure:
        """Write a snapshot's files into `dest`, protected ones as the base has them."""
        record = self._records.get(workspace_id)
        if record is None:
            return _conflict(f"Workspace {workspace_id} was not made by the harness.")
        if commit not in self._commits:
            return _invalid(f"The commit {commit} is not in the stage.")
        target = Path(dest)
        if not target.is_dir() or any(target.iterdir()):
            return _invalid(f"The folder {dest} is not an empty folder.")
        base = self._commits[record.handle.base]
        _write_files(target, _exported(self._commits[commit], base, rules))
        return None

    async def discard(self, workspace_id: str) -> None | Failure:
        """Remove the copy and its scratch, and keep the record as discarded."""
        record = self._records.get(workspace_id)
        if record is None:
            return _conflict(f"Workspace {workspace_id} was not made by the harness.")
        ended = await self.end_processes(workspace_id)
        record.discarded = True
        for place in self._folders(workspace_id):
            shutil.rmtree(place, ignore_errors=True)
        if ended is None:
            # As the git adapter takes its wall's files away once none is
            # left, so a later discard ends nothing.
            self.walls_up.discard(workspace_id)
            return None
        return replace(
            ended,
            effect="done",
            message=f"Workspace {workspace_id} is discarded, but {ended.message}",
        )

    async def mark_tainted(self, workspace_id: str) -> None | Failure:
        """Mark the workspace as read by a run that read text from outside."""
        record = self._records.get(workspace_id)
        if record is None:
            return _conflict(f"Workspace {workspace_id} was not made by the harness.")
        record.tainted = True
        return None

    async def mark_kept_here(self, workspace_id: str, at: str) -> None | Failure:
        """Mark the workspace as worked in by a run kept on this Mac, last at `at`."""
        record = self._records.get(workspace_id)
        if record is None:
            return _conflict(f"Workspace {workspace_id} was not made by the harness.")
        record.kept_here = True
        record.kept_at = max(at, record.kept_at or "")
        return None

    async def send_out(
        self, workspace_id: str, said_at: str
    ) -> WorkspaceHandle | Failure:
        """Take the kept mark off by your yes, unless it is newer than the yes."""
        record = self._records.get(workspace_id)
        if record is None:
            return _conflict(f"Workspace {workspace_id} was not made by the harness.")
        if (record.kept_at or "") <= said_at:
            record.kept_here = False
        return self._handle(record)

    async def end_processes(self, workspace_id: str) -> None | Failure:
        """Note the end, and give `end_failure`: a made-up copy runs nothing."""
        if workspace_id not in self.walls_up:
            return None
        self.processes_ended.append(workspace_id)
        return self.end_failure

    async def workspaces(self) -> tuple[WorkspaceInfo, ...] | Failure:
        """List every workspace, and every copy folder that has no record."""
        listed = [self._info(workspace_id) for workspace_id in sorted(self._records)]
        copies = self._root / "copies"
        found = sorted(p.name for p in copies.iterdir()) if copies.is_dir() else []
        listed.extend(_unfinished(name) for name in found if name not in self._records)
        return tuple(listed)

    def _info(self, workspace_id: str) -> WorkspaceInfo:
        record = self._records[workspace_id]
        return WorkspaceInfo(
            workspace_id=workspace_id,
            repo=record.request.repo,
            state="discarded" if record.discarded else "ready",
            base=record.handle.base,
            branch_tip=None if record.discarded else record.last_save,
            created_at=record.created_at,
            tainted=record.tainted,
            kept_here=record.kept_here,
            job=record.request.job,
            request=record.request,
        )

    def _handle(self, record: _Record) -> WorkspaceHandle:
        return replace(
            record.handle, tainted=record.tainted, kept_here=record.kept_here
        )

    def _folders(self, workspace_id: str) -> tuple[Path, Path]:
        return (
            self._root / "copies" / workspace_id,
            self._root / "scratch" / workspace_id,
        )

    def _code_commits(
        self, repo: MadeUpRepo, request: WorkspaceRequest
    ) -> tuple[str, str] | Failure:
        if request.head is not None:
            return _invalid("A copy in code mode starts at its base, with no head.")
        base = self._commit_named(repo, request.base)
        if base is None:
            return _invalid("The base is not a commit of the repository.")
        return base, base

    def _review_commits(
        self, workspace_id: str, request: WorkspaceRequest
    ) -> tuple[str, str] | Failure:
        # Each made-up branch is one commit with no history, so the only
        # commit of the fetched base branch is its tip, the merge base.
        fetched = self._stage.pulls.get((request.repo, workspace_id))
        if fetched is None or request.head != fetched.head:
            return _invalid("The head is not the pull request's head fetched for it.")
        if request.base != fetched.merge_base:
            return _invalid(
                f"The base {request.base} is not a commit of the fetched base branch."
            )
        return fetched.merge_base, fetched.head

    def _commit_named(self, repo: MadeUpRepo, name: str | None) -> str | None:
        branch = repo.default_branch if name is None else name
        if branch in repo.branches:
            return commit_of_files(repo.branches[branch])
        tips = {commit_of_files(files) for files in repo.branches.values()}
        return name if name in tips else None


def joined_repo(repos: Mapping[str, MadeUpRepo], name: str) -> MadeUpRepo:
    """Give the made-up repository a copy of several is made from.

    Its one branch has the files of each one's default branch, in its folder.
    """
    files = {
        f"{folder}/{path}": data
        for repo, folder in folders_of(name).items()
        for path, data in repos[repo].branches[repos[repo].default_branch].items()
    }
    return MadeUpRepo({"main": files})


def commit_of_files(files: Mapping[str, bytes]) -> str:
    """Give the commit the fake names a branch of these files by."""
    return commit_of_save(_plain(files))


def _plain(files: Mapping[str, bytes]) -> MadeUpFiles:
    return {path: (_FILE_MODE, data) for path, data in files.items()}


def commit_of_save(files: MadeUpFiles) -> str:
    """Give the commit the fake names a save of these files by."""
    digest = hashlib.sha1(usedforsecurity=False)
    for path in sorted(files):
        mode, data = files[path]
        digest.update(f"{mode} {path}\0".encode() + hashlib.sha1(data).digest())
    return digest.hexdigest()


def _read_files(folder: Path) -> dict[str, tuple[str, bytes]]:
    files: dict[str, tuple[str, bytes]] = {}
    for top, dirs, names in os.walk(folder):
        place = Path(top)
        if place == folder:
            # The copy's own git folder and the notes are never saved.
            dirs[:] = [d for d in dirs if d != ".git" and name_key(d) != NOTES_FOLDER]
            names = [n for n in names if name_key(n) != NOTES_FOLDER]
        for name in [*names, *(d for d in dirs if (place / d).is_symlink())]:
            path = place / name
            relative = path.relative_to(folder).as_posix()
            found = path.lstat().st_mode
            if stat.S_ISLNK(found):
                files[relative] = (LINK_MODE, os.readlink(path).encode())
            elif stat.S_ISREG(found):
                runs = found & stat.S_IXUSR
                files[relative] = (_RUN_MODE if runs else _FILE_MODE, path.read_bytes())
            # As git does, a socket, a pipe or a device is never saved.
    return files


def _entries(files: MadeUpFiles) -> list[TreeEntry]:
    folders = {
        "/".join(path.split("/")[:end])
        for path in files
        for end in range(1, path.count("/") + 1)
    }
    entries = [TreeEntry("040000", "tree", "", folder) for folder in sorted(folders)]
    for path, (mode, data) in sorted(files.items()):
        target = data.decode("utf-8", "surrogateescape") if mode == LINK_MODE else None
        entries.append(TreeEntry(mode, "blob", "", path, target))
    return entries


def _write_files(folder: Path, files: MadeUpFiles) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    links = [(path, data) for path, (mode, data) in files.items() if mode == LINK_MODE]
    for path, (mode, data) in sorted(files.items()):
        if mode == LINK_MODE:
            continue
        place = folder / path
        place.parent.mkdir(parents=True, exist_ok=True)
        place.write_bytes(data)
        place.chmod(0o755 if mode == _RUN_MODE else 0o644)
    for path, data in links:
        place = folder / path
        place.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(data.decode("utf-8", "surrogateescape"), place)


def _exported(
    snapshot: MadeUpFiles, base: MadeUpFiles, rules: TestRules
) -> MadeUpFiles:
    protected = protected_paths(rules)

    def kept(path: str) -> bool:
        name = path.split("/")[-1]
        guarded = any(is_under(path, p) for p in protected)
        return guarded or is_runner_name(name, rules.runner_files)

    # A path where a protected path's folder is, or a folder of a file
    # kept from the base, would take that file's place. A path inside a
    # file kept from the base would make that file's path a folder.
    taken = [*protected, *(path for path in base if kept(path))]

    def in_the_way(path: str) -> bool:
        return any(is_above(path, p) or is_above(p, path) for p in taken)

    return {
        **{
            path: f
            for path, f in snapshot.items()
            if not kept(path) and not in_the_way(path)
        },
        **{path: f for path, f in base.items() if kept(path)},
    }


def _change(base: MadeUpFiles, files: MadeUpFiles, commit: str) -> Snapshot:
    changed: list[ChangedFile] = []
    texts: list[str] = []
    for path in sorted(set(base) | set(files), key=lambda p: p.encode()):
        before, after = base.get(path), files.get(path)
        if before == after:
            continue
        counts, text = _lines(path, before, after)
        changed.append(
            ChangedFile(
                path=path,
                status=_status(before, after),
                added=None if counts is None else counts[0],
                removed=None if counts is None else counts[1],
                size=0 if after is None else len(after[1]),
            )
        )
        texts.append(text)
    whole = "".join(texts)
    raw = whole.encode()
    cut = len(raw) > _MOST_DIFF_BYTES
    if cut:
        whole = raw[:_MOST_DIFF_BYTES].decode("utf-8", "ignore")
    return Snapshot(
        commit=commit,
        tree=commit,
        files=tuple(changed),
        added=sum(f.added or 0 for f in changed),
        removed=sum(f.removed or 0 for f in changed),
        diff_text=whole,
        diff_cut=cut,
        problem=None,
        not_plain_python=tuple(
            path
            for path in (f.path for f in changed if f.status != "deleted")
            if is_python_path(path)
            and (files[path][0] == LINK_MODE or not is_plain_python(files[path][1]))
        ),
    )


def _status(
    before: tuple[str, bytes] | None, after: tuple[str, bytes] | None
) -> ChangeStatus:
    if before is None:
        return "added"
    if after is None:
        return "deleted"
    if (before[0] == LINK_MODE) != (after[0] == LINK_MODE):
        return "type_changed"
    return "modified"


def _lines(
    path: str, before: tuple[str, bytes] | None, after: tuple[str, bytes] | None
) -> tuple[tuple[int, int] | None, str]:
    old = b"" if before is None else before[1]
    new = b"" if after is None else after[1]
    if b"\0" in old or b"\0" in new:
        return None, f"Binary files a/{path} and b/{path} differ\n"
    lines = list(
        difflib.unified_diff(
            old.decode("utf-8", "replace").splitlines(keepends=True),
            new.decode("utf-8", "replace").splitlines(keepends=True),
            f"a/{path}",
            f"b/{path}",
        )
    )
    if not lines:
        # An empty file added or removed, or only the mode changed: git
        # still writes the file's header, so every change has some text.
        return (0, 0), f"diff --git a/{path} b/{path}\n"
    added = sum(1 for line in lines[2:] if line.startswith("+"))
    removed = sum(1 for line in lines[2:] if line.startswith("-"))
    return (added, removed), "".join(lines)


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


def _refused(problem: str) -> Snapshot:
    return Snapshot(None, None, (), 0, 0, "", False, problem, ())


def _conflict(message: str) -> Failure:
    return Failure(kind="conflict", effect="none", message=message, source=_SOURCE)


def _invalid(message: str) -> Failure:
    return Failure(kind="invalid_input", effect="none", message=message, source=_SOURCE)

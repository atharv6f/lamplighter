"""Each workspace adapter the contract tests run on, built over the made-up repos."""

import hashlib
import os
import shutil
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from lamplighter.adapters import FakeWallProcesses, SystemClock
from lamplighter.adapters.git_workspace import GitRepo, GitWorkspace
from lamplighter.adapters.in_memory import InMemoryWorkspace, MadeUpRepo
from lamplighter.ports import CopyWall, Executor, Failure, Workspace
from tests.direct_executor import DirectExecutor
from tests.workspace_kit import CODE_RULES

GIT = shutil.which("git") or "/usr/bin/git"
UV = shutil.which("uv") or "/opt/homebrew/bin/uv"
# The made-up commits' author and dates, so a source is the same each time.
_MADE_UP = {
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_AUTHOR_NAME": "Sam Example",
    "GIT_AUTHOR_EMAIL": "sam@example.invalid",
    "GIT_COMMITTER_NAME": "Sam Example",
    "GIT_COMMITTER_EMAIL": "sam@example.invalid",
    "GIT_AUTHOR_DATE": "@1764400000 +0000",
    "GIT_COMMITTER_DATE": "@1764400000 +0000",
    "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
}


@dataclass(frozen=True, slots=True)
class WorkspaceKind:
    """One adapter, and how to read back each source it copies from.

    `source_hash` hashes everything a create could change in a source:
    for a real repository its files, index and `.git`. `leave_undying`
    leaves a process behind a copy's wall that no kill ends, and
    `let_end` lets the next kill end it. `leave_unfinished` leaves the
    folder of a copy whose create was killed part way, and gives it.
    """

    workspace: Workspace
    source_hash: Callable[[str], str]
    leave_undying: Callable[[str], None]
    let_end: Callable[[str], None]
    leave_unfinished: Callable[[str], Path]


def _in_memory(root: Path, repos: Mapping[str, MadeUpRepo]) -> WorkspaceKind:
    def source_hash(name: str) -> str:
        digest = hashlib.sha256()
        for branch, files in sorted(repos[name].branches.items()):
            for path, data in sorted(files.items()):
                digest.update(f"{branch}\0{path}\0".encode() + data)
        return digest.hexdigest()

    rules = {name: replace(CODE_RULES, repo=name) for name in repos}
    workspace = InMemoryWorkspace(root, repos, rules)

    def leave_undying(workspace_id: str) -> None:
        workspace.end_failure = Failure(
            kind="unavailable",
            effect="unknown",
            message=f"a process behind the wall of {workspace_id} still runs.",
            source="test",
        )

    def let_end(_: str) -> None:
        workspace.end_failure = None

    def leave_unfinished(workspace_id: str) -> Path:
        folder = root / "copies" / workspace_id
        folder.mkdir(parents=True)
        workspace.walls_up.add(workspace_id)
        return folder

    return WorkspaceKind(
        workspace, source_hash, leave_undying, let_end, leave_unfinished
    )


def made_up_source(folder: Path, repo: MadeUpRepo) -> None:
    """Make a real git repository at `folder` with each branch of `repo`."""
    folder.mkdir(parents=True)
    _git(folder, "init", "-q", "-b", repo.default_branch)
    others = [b for b in repo.branches if b != repo.default_branch]
    for branch in [repo.default_branch, *others]:
        if branch != repo.default_branch:
            _git(folder, "switch", "-q", "--orphan", branch)
        for path in folder.iterdir():
            if path.name != ".git":
                shutil.rmtree(path) if path.is_dir() else path.unlink()
        for path, data in repo.branches[branch].items():
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            (folder / path).write_bytes(data)
        _git(folder, "add", "-A")
        _git(folder, "commit", "-q", "--allow-empty", "-m", f"The {branch} branch")
    _git(folder, "switch", "-q", repo.default_branch)


def _git(folder: Path, *args: str) -> None:
    subprocess.run([GIT, *args], cwd=folder, env=_MADE_UP, check=True)


def tree_hash(folder: Path) -> str:
    """Hash every path under `folder`, and the bytes of each file."""
    digest = hashlib.sha256()
    for path in sorted(folder.rglob("*")):
        digest.update(str(path.relative_to(folder)).encode() + b"\0")
        if path.is_file() and not path.is_symlink():
            digest.update(path.read_bytes())
    return digest.hexdigest()


def _git_kind(root: Path, repos: Mapping[str, MadeUpRepo]) -> WorkspaceKind:
    sources = root.parent / "sources"
    settings: dict[str, GitRepo] = {}
    for name, repo in repos.items():
        made_up_source(sources / name, repo)
        rules = replace(CODE_RULES, repo=name)
        settings[name] = GitRepo(name, str(sources / name), repo.default_branch, rules)

    def walls(wall: CopyWall) -> Executor:
        return DirectExecutor(Path(wall.work), SystemClock())

    processes = FakeWallProcesses()
    workspace = GitWorkspace(
        str(root), settings, GIT, UV, _MADE_UP["PATH"], walls, processes
    )

    def leave_undying(workspace_id: str) -> None:
        marker = str(root / "walls" / workspace_id)
        processes.start(marker)
        processes.undying.add(marker)

    def let_end(workspace_id: str) -> None:
        processes.undying.discard(str(root / "walls" / workspace_id))

    def leave_unfinished(workspace_id: str) -> Path:
        folder = root / "copies" / workspace_id
        folder.mkdir(parents=True)
        # The marker is made before the copy's first command.
        (root / "walls").mkdir(exist_ok=True)
        (root / "walls" / workspace_id).touch()
        return folder

    return WorkspaceKind(
        workspace,
        lambda name: tree_hash(sources / name),
        leave_undying,
        let_end,
        leave_unfinished,
    )


KINDS: dict[str, Callable[[Path, Mapping[str, MadeUpRepo]], WorkspaceKind]] = {
    "in_memory": _in_memory,
    "git": _git_kind,
}

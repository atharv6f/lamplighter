"""Each workspace adapter the contract tests run on, built over the made-up repos."""

import asyncio
import hashlib
import shutil
import subprocess
import sys
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from lamplighter.adapters import FakeWallProcesses, SystemClock
from lamplighter.adapters.git_remote import GitRemote, script_helper
from lamplighter.adapters.git_workspace import GitRepo, GitWorkspace
from lamplighter.adapters.in_memory import (
    InMemoryRepoRemote,
    InMemoryWorkspace,
    MadeUpPull,
    MadeUpRepo,
    MadeUpStage,
)
from lamplighter.ports import (
    CopyWall,
    Executor,
    Failure,
    PullHeads,
    RepoRemote,
    Workspace,
)
from tests.contract.made_up_git import GIT, MADE_UP, UV
from tests.contract.remotes import FORK, OWN, made_up_remote
from tests.direct_executor import DirectExecutor
from tests.github_sign_in import fetched_with_no_account, no_fetch, signed_out
from tests.workspace_kit import CODE_RULES, SHOP_FORK


@dataclass(frozen=True, slots=True)
class WorkspaceKind:
    """One adapter, and how to read back each source it copies from.

    `source_hash` hashes everything a create could change in a source:
    for a real repository its files, index and `.git`. `leave_undying`
    leaves a process behind a copy's wall that no kill ends, and
    `let_end` lets the next kill end it. `leave_unfinished` leaves the
    folder of a copy whose create was killed part way, and gives it.
    `fetch_pull` fetches the shop's pull request of that number against
    main for a workspace's id, as a review's start does, with the
    remote that shares the workspace's stage.
    """

    workspace: Workspace
    source_hash: Callable[[str], str]
    leave_undying: Callable[[str], None]
    let_end: Callable[[str], None]
    leave_unfinished: Callable[[str], Path]
    fetch_pull: Callable[[str, int], PullHeads]


def _in_memory(root: Path, repos: Mapping[str, MadeUpRepo]) -> WorkspaceKind:
    # The fork's head is a branch of the made-up shop, so a copy can be
    # made of it; the remote does not list it.
    shop = MadeUpRepo({**repos["shop"].branches, "fork-7": SHOP_FORK})
    repos = {**repos, "shop": shop}
    pulls = {
        OWN: MadeUpPull("discount", own=True),
        FORK: MadeUpPull("fork-7", own=False),
    }
    # The remote records what it fetched for each workspace id on the
    # stage, and the workspace checks a review's commits against it.
    stage = MadeUpStage()
    remote = InMemoryRepoRemote(repos, {"shop": pulls}, stage=stage)

    def source_hash(name: str) -> str:
        digest = hashlib.sha256()
        for branch, files in sorted(repos[name].branches.items()):
            for path, data in sorted(files.items()):
                digest.update(f"{branch}\0{path}\0".encode() + data)
        return digest.hexdigest()

    rules = {name: replace(CODE_RULES, repo=name) for name in repos}
    workspace = InMemoryWorkspace(root, repos, rules, stage)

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

    def fetch_pull(workspace_id: str, number: int) -> PullHeads:
        return fetched(remote, workspace_id, number)

    return WorkspaceKind(
        workspace, source_hash, leave_undying, let_end, leave_unfinished, fetch_pull
    )


def fetched(remote: RepoRemote, workspace_id: str, number: int) -> PullHeads:
    """Fetch the shop's pull request `number` against main, or fail the test."""
    heads = asyncio.run(remote.fetch_pull("shop", number, "main", workspace_id))
    assert isinstance(heads, PullHeads), heads
    return heads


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
    subprocess.run([GIT, *args], cwd=folder, env=MADE_UP, check=True)


def tree_hash(folder: Path) -> str:
    """Hash every path under `folder`, and the bytes of each file."""
    digest = hashlib.sha256()
    for path in sorted(folder.rglob("*")):
        digest.update(str(path.relative_to(folder)).encode() + b"\0")
        if path.is_file() and not path.is_symlink():
            digest.update(path.read_bytes())
    return digest.hexdigest()


def _git_kind(root: Path, repos: Mapping[str, MadeUpRepo]) -> WorkspaceKind:
    """Give the copies of repositories in folders of yours."""
    sources = root.parent / "sources"
    settings = {
        name: GitRepo(
            name,
            str(sources / name),
            repo.default_branch,
            replace(CODE_RULES, repo=name),
        )
        for name, repo in repos.items()
    }
    return _git_kind_on(root, repos, settings, no_fetch)


def _hosted_kind(root: Path, repos: Mapping[str, MadeUpRepo]) -> WorkspaceKind:
    """Give the copies of repositories that are only on a remote."""
    sources = root.parent / "sources"
    settings = {
        name: GitRepo(name, None, None, replace(CODE_RULES, repo=name))
        for name in repos
    }
    remote = GitRemote(
        str(root),
        {name: (sources / name).as_uri() for name in repos},
        GIT,
        MADE_UP["PATH"],
        script_helper(sys.executable),
        signed_out,
    )
    return _git_kind_on(
        root, repos, settings, fetched_with_no_account(remote.fetch_for_copy)
    )


def _git_kind_on(
    root: Path,
    repos: Mapping[str, MadeUpRepo],
    settings: Mapping[str, GitRepo],
    fetch: Callable[[str], Awaitable[Mapping[str, str] | Failure]],
) -> WorkspaceKind:
    sources = root.parent / "sources"
    for name, repo in repos.items():
        made_up_source(sources / name, repo)

    def walls(wall: CopyWall) -> Executor:
        return DirectExecutor(Path(wall.work), SystemClock())

    processes = FakeWallProcesses()
    workspace = GitWorkspace(
        str(root), settings, GIT, UV, MADE_UP["PATH"], walls, processes, fetch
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

    def fetch_pull(workspace_id: str, number: int) -> PullHeads:
        # The remote is made at the first fetch, as few tests need one.
        origin = root.parent / "remote.git"
        if not origin.exists():
            made_up_remote(root.parent / "remote-work", origin)
        remote = GitRemote(
            str(root),
            {"shop": origin.as_uri()},
            GIT,
            MADE_UP["PATH"],
            script_helper(sys.executable),
            signed_out,
        )
        return fetched(remote, workspace_id, number)

    return WorkspaceKind(
        workspace,
        lambda name: tree_hash(sources / name),
        leave_undying,
        let_end,
        leave_unfinished,
        fetch_pull,
    )


KINDS: dict[str, Callable[[Path, Mapping[str, MadeUpRepo]], WorkspaceKind]] = {
    "in_memory": _in_memory,
    "git": _git_kind,
    "hosted": _hosted_kind,
}

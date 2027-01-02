"""Copies of several made-up repositories at once, on git and on the fakes."""

import sys
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from lamplighter.adapters import FakeWallProcesses, SystemClock
from lamplighter.adapters.git_remote import GitRemote, script_helper
from lamplighter.adapters.git_workspace import GitRepo, GitWorkspace
from lamplighter.adapters.in_memory import (
    InMemoryRepoRemote,
    InMemoryWorkspace,
    MadeUpRepo,
    MadeUpStage,
    joined_repo,
)
from lamplighter.ports import (
    CopyWall,
    Executor,
    RepoRemote,
    TestRules,
    Workspace,
    joined_name,
)
from tests.contract.made_up_git import GIT, MADE_UP, UV
from tests.contract.workspaces import made_up_source
from tests.direct_executor import DirectExecutor
from tests.github_sign_in import fetched_with_no_account, signed_in
from tests.workspace_kit import CODE_RULES

SITE, CATALOGUE = "made-up/site", "made-up/catalogue"
BOTH = joined_name((SITE, CATALOGUE))
REPOS = {
    SITE: MadeUpRepo({"trunk": {"README.md": b"A site.\n", "a/page.py": b"A = 1\n"}}),
    CATALOGUE: MadeUpRepo({"main": {"README.md": b"A catalogue.\n"}}),
}
REPOS[SITE] = replace(REPOS[SITE], default_branch="trunk")
# What a repository picked from GitHub has: nothing protected, no command.
PICKED_RULES = replace(
    CODE_RULES, repo=BOTH, command=(), protected=(), runner_files=(), modules=()
)


@dataclass(frozen=True)
class Several:
    """The copies of `BOTH`, and the remotes they come from and are pushed to."""

    workspace: Workspace
    remote: RepoRemote
    rules: TestRules = PICKED_RULES


def _in_memory(root: Path) -> Several:
    stage = MadeUpStage()
    repos = {**REPOS, BOTH: joined_repo(REPOS, BOTH)}
    workspace = InMemoryWorkspace(root, repos, {BOTH: PICKED_RULES}, stage)
    return Several(workspace, InMemoryRepoRemote(REPOS, {}, stage=stage))


def _git(root: Path) -> Several:
    origins = root / "origins"
    for name, repo in REPOS.items():
        made_up_source(origins / name, repo)

    def walls(wall: CopyWall) -> Executor:
        return DirectExecutor(Path(wall.work), SystemClock())

    remote = GitRemote(
        str(root / "code"),
        {name: (origins / name).as_uri() for name in REPOS},
        GIT,
        MADE_UP["PATH"],
        script_helper(sys.executable),
        signed_in("made-up-token"),
    )
    workspace = GitWorkspace(
        str(root / "code"),
        {BOTH: GitRepo(BOTH, None, None, PICKED_RULES)},
        GIT,
        UV,
        MADE_UP["PATH"],
        walls,
        FakeWallProcesses(),
        fetched_with_no_account(remote.fetch_for_copy),
    )
    return Several(workspace, remote)


SEVERAL_KINDS: dict[str, Callable[[Path], Several]] = {
    "in_memory": _in_memory,
    "git": _git,
}

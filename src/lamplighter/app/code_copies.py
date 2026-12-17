"""Builds the copies of the repositories in `[code]`, each behind its own wall.

The service makes its coding sessions' copies with these, the copy
commands read them, and so does the link's reader, which lists the copies
and shows their changes with no service running.
"""

from pathlib import Path

from lamplighter.adapters.git_workspace import GitRepo, GitWorkspace
from lamplighter.adapters.seatbelt import (
    CodingWall,
    SeatbeltExecutor,
    SeatbeltWallProcesses,
)
from lamplighter.app.code_settings import CodeSettings, rules_of_repo
from lamplighter.app.config import Config
from lamplighter.app.repos_now import ReposNow
from lamplighter.core import Held
from lamplighter.ports import Clock, CopyWall, Executor


def code_workspace(
    config: Config, held: Held[CodeSettings], clock: Clock
) -> GitWorkspace:
    """Build the copies of the repositories in the `[code]` held, each behind a wall."""
    code = held.get()
    repos = ReposNow(
        held,
        lambda repo, now: GitRepo(
            repo.name, repo.path, repo.default_branch, rules_of_repo(repo, now)
        ),
    )

    def walls(wall: CopyWall) -> Executor:
        # The workspace's own commands, git and the sync, need no network,
        # so they reach only unix sockets in the copy's own two folders.
        return copy_executor(config, clock, wall, None)

    return GitWorkspace(
        code.dir,
        repos,
        code.git,
        code.uv,
        copy_path(code),
        walls,
        SeatbeltWallProcesses(clock),
    )


def copy_path(code: CodeSettings) -> str:
    """Give the PATH of the commands the workspace runs in a copy.

    git and uv find their own helpers beside them, and the rest is the
    system's. uv's folder is added whenever `code.uv` is an absolute path,
    so a repository that asks for uv, saved while the service runs, finds
    it with no restart. A relative one is left out: the settings check it
    only when a repository asks for uv, and it would put a folder of the
    copy on the PATH, ahead of the system's tools.
    """
    folders = [str(Path(code.git).parent)]
    if Path(code.uv).is_absolute():
        folders.append(str(Path(code.uv).parent))
    return ":".join(dict.fromkeys((*folders, "/usr/bin", "/bin")))


def copy_executor(
    config: Config, clock: Clock, wall: CopyWall, shut: tuple[int, ...] | None
) -> SeatbeltExecutor:
    """Build the executor behind one copy's wall: its folders, frozen set and marker.

    Its commands may serve and reach unix sockets in the copy's work and
    scratch folders. With `shut` None it reaches no other network, not even
    this Mac's own. With ports, it reaches this Mac's own addresses too but
    for those ports, and nothing else.
    """
    coding = CodingWall(wall.frozen, shut, wall.marker)
    return SeatbeltExecutor(
        wall.work, wall.scratch, config.store.dir, config.protected, clock, coding
    )

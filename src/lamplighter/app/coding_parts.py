"""What the service makes each coding session's ports from, and each copy's tools."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

from lamplighter.app.chat import Tooling
from lamplighter.app.config import Config
from lamplighter.core import CodingLimits
from lamplighter.ports import BlobStore, TestRules, Workspace, WorkspaceHandle


@dataclass(frozen=True)
class CopyTooling:
    """The tools of a run in one copy, how to close them, and whether they are busy.

    `close` closes the folders they hold open. `busy` says a change of
    theirs is still being written, as one a cut-off call left running.
    """

    tooling: Tooling
    close: Callable[[], None]
    busy: Callable[[], bool]


@dataclass(frozen=True)
class CodingBuild:
    """The parts of coding sessions that `main` builds from `[code]`.

    `rules` are each repository's test rules, by its name, and `limits` a
    coding run's. `tooling(config, blobs, handle)` gives the tools of a
    run on `config` in the copy a handle names, working there behind the
    copy's wall, and `private_tooling` the same with the web closed.
    `git_problem()` says what is wrong with the git `[code]` names, or None
    when it will do.
    """

    workspace: Workspace
    rules: Mapping[str, TestRules]
    limits: CodingLimits
    tooling: Callable[[Config, BlobStore, WorkspaceHandle], CopyTooling]
    private_tooling: Callable[[Config, BlobStore, WorkspaceHandle], CopyTooling]
    git_problem: Callable[[], Awaitable[str | None]]


class CopyToolings:
    """Each copy's tools on each config, kept for the next run on both.

    The worker takes one turn at a time, and asks for a copy's tools on the
    turn's config as the turn starts, so no turn uses the tools of another
    copy or another config. Those are closed then, as each copy's tools
    hold open folders and an always-on service works through copies
    without end. Tools that are still busy are kept: a change a cut-off
    call left running is still guarded, so the copy's next run cannot
    write the file again before it ends. They are closed at a later turn,
    once idle. The guard is the work folder's, so tools on another config
    in the same copy wait for it too.
    """

    def __init__(self, build: Callable[[Config, WorkspaceHandle], CopyTooling]) -> None:
        """Make each copy's tools on a config with `build`."""
        self._build = build
        self._kept: dict[tuple[str, str], CopyTooling] = {}

    def of(self, config_id: str, config: Config, handle: WorkspaceHandle) -> Tooling:
        """Give the tools on `config`, stored as `config_id`, of a handle's copy.

        Every other kept set that is idle is closed first.
        """
        key = (config_id, handle.workspace_id)
        for other, kept in list(self._kept.items()):
            if other != key and not kept.busy():
                del self._kept[other]
                kept.close()
        made = self._kept.get(key)
        if made is None:
            made = self._build(config, handle)
            self._kept[key] = made
        return made.tooling

    def kill_all(self) -> None:
        """Kill every command of the kept tools still running."""
        for kept in self._kept.values():
            kept.tooling.executor.kill_all()

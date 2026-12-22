"""What the service makes each coding session's ports from, and each copy's tools."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

from lamplighter.app.chat import Tooling
from lamplighter.app.code_settings import CodeSettings
from lamplighter.app.config import Config
from lamplighter.core import CodingLimits, Held, NoCoding, ReviewStartParts
from lamplighter.ports import (
    BlobStore,
    Failure,
    TestRules,
    TestRunner,
    Workspace,
    WorkspaceHandle,
)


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
    copy's wall, or `unavailable` when the copy's folder cannot be opened.
    `private_tooling` is the same with the web closed and none of your
    connectors. `git_problem()` says what is wrong with the git `[code]` names, or None
    when it will do. `clear_test_runs()` clears the tests' runs a stopped
    service left, and gives what could not be cleared. `review` is what a
    review's start fetches and tests with. `default_branches` gives each
    repository's default branch by its name, which a review asked for on
    Telegram is made against. `tests` runs a repository's tests, which
    judge a coding job's run. `code` holds the `[code]` settings as they
    are now: the maps above read their repositories from it at each use,
    so a repository saved through the owner link puts its new settings
    there and is taken up with no restart.
    """

    workspace: Workspace
    rules: Mapping[str, TestRules]
    limits: CodingLimits
    tooling: Callable[[Config, BlobStore, WorkspaceHandle], CopyTooling | Failure]
    private_tooling: Callable[
        [Config, BlobStore, WorkspaceHandle], CopyTooling | Failure
    ]
    git_problem: Callable[[], Awaitable[str | None]]
    clear_test_runs: Callable[[], Awaitable[tuple[str, ...]]]
    review: ReviewStartParts
    default_branches: Mapping[str, str]
    tests: TestRunner
    code: Held[CodeSettings]


def held_code(coding: CodingBuild | NoCoding) -> Held[CodeSettings] | None:
    """Give the `[code]` coding sessions read, or None when coding is off."""
    return coding.code if isinstance(coding, CodingBuild) else None


class CopyToolings:
    """Each copy's tools on each config, kept for the next run on both.

    Only the coding lane's worker asks for a copy's tools, and it takes one
    turn at a time, asking for them on the turn's config as the turn
    starts, so no turn uses the tools of another copy or another config.
    Those are closed then, as each copy's tools hold open folders and an
    always-on service works through copies without end. Tools that are
    still busy are kept: a change a cut-off call left running is still
    guarded, so the copy's next run cannot write the file again before it
    ends. They are closed at a later turn, once idle. The guard is the work
    folder's, so tools on another config in the same copy wait for it too.
    """

    def __init__(
        self,
        build: Callable[[Config, WorkspaceHandle], CopyTooling | Failure],
        swaps: Callable[[], int],
    ) -> None:
        """Make each copy's tools on a config with `build`.

        `swaps` counts how many times your connectors were built again,
        which the tools hold: tools kept from before a swap are not given
        again, and are closed once idle as another copy's are.
        """
        self._build = build
        self._swaps = swaps
        self._kept: dict[tuple[str, str, int], CopyTooling] = {}

    def of(
        self, config_id: str, config: Config, handle: WorkspaceHandle
    ) -> Tooling | Failure:
        """Give the tools on `config`, stored as `config_id`, of a handle's copy.

        Every other kept set that is idle is closed first. Tools that could
        not be built are not kept, so the next turn tries again.
        """
        key = (config_id, handle.workspace_id, self._swaps())
        for other, kept in list(self._kept.items()):
            if other != key and not kept.busy():
                del self._kept[other]
                kept.close()
        made = self._kept.get(key)
        if made is None:
            made = self._build(config, handle)
            if isinstance(made, Failure):
                return made
            self._kept[key] = made
        return made.tooling

    def close_all(self) -> None:
        """Close every kept set, busy or not, as the service stops.

        Their commands are killed first. A change a cut-off call left
        running in a thread keeps the handles of its own walk, and a walk
        that starts after this is refused.
        """
        for kept in self._kept.values():
            kept.close()
        self._kept.clear()

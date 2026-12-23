"""The rules of one repository's tests: what runs, and what a change may not touch."""

from dataclasses import dataclass, replace
from typing import ClassVar, Literal

type RepoEnv = Literal["uv", "none"]


@dataclass(frozen=True, slots=True)
class TestRules:
    """How one repository's tests are run on a change, and what a change may not touch.

    `command` is run as given, never through a shell, for at most `seconds`.
    With none, as for a repository picked from GitHub, the harness runs no
    tests of its own: the agent finds and runs them in its copy.
    `protected` are the paths, relative to the repository, that a change
    may not make or change: a folder protects each file the base has in
    it, and a path the base lacks cannot be made. `runner_files` are file
    names that may be made or changed nowhere, since the test runner or
    Python loads them on their own. `modules` are the names the command
    runs with `-m`, which a change may not add at the top of the tree. A
    file or link the change puts where a protected path's folder is, is
    not taken either. Paths and names are compared after case folding and
    Unicode form NFD, as a Mac's disk compares them. `env` says whether
    the harness builds a uv environment for the tests, `loopback` whether
    they may use the Mac's own network, and `record` the folders whose
    Python files the recorder watches. `max_lines` and `max_files` cap a
    change; None means no cap.

    A review's rules protect nothing and cap nothing, so its tests run the
    head of the pull request as it is.
    """

    # A class whose name starts with Test is not a test, and says so.
    __test__: ClassVar[bool] = False

    repo: str
    command: tuple[str, ...]
    seconds: int
    protected: tuple[str, ...]
    runner_files: tuple[str, ...]
    modules: tuple[str, ...]
    env: RepoEnv
    loopback: bool
    record: tuple[str, ...]
    max_lines: int | None
    max_files: int | None


def review_rules(rules: TestRules) -> TestRules:
    """Give a review's rules: these, with nothing protected and nothing capped.

    The pull request is someone else's change, tests included, so its
    copy freezes none of its paths and its tests run as it has them.
    """
    return replace(
        rules,
        protected=(),
        runner_files=(),
        modules=(),
        max_lines=None,
        max_files=None,
    )

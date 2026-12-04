"""The port that runs a repository's tests on a fresh export of one snapshot."""

from dataclasses import dataclass
from typing import ClassVar, Literal, Protocol

from lamplighter.ports.test_rules import TestRules

type TestEnd = Literal["exited", "timed_out", "signal", "could_not_run", "stopped"]


@dataclass(frozen=True, slots=True)
class TestJob:
    """One run of a repository's tests on one snapshot.

    `changed` are the Python files of the snapshot that changed, whose
    lines the recorder watches when the rules' `record` names their folder.
    """

    # A class whose name starts with Test is not a test, and says so.
    __test__: ClassVar[bool] = False

    workspace_id: str
    commit: str
    rules: TestRules
    changed: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class LinesSeen:
    """For one Python file: its function lines, and those a test ran.

    A function line is a line of a function's body, less the `def` line,
    so a line that runs only as the file is imported is never one.
    """

    path: str
    lines: tuple[int, ...]
    ran: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class TestReport:
    """How the test command ended, its output's tail and the lines seen.

    `exit_code` is the command's own, and None unless it `exited`.
    `output_tail` is the last 16,000 characters of what it printed.
    `seen` is None when the recorder was off.
    """

    __test__: ClassVar[bool] = False

    ended: TestEnd
    exit_code: int | None
    output_tail: str
    seen: tuple[LinesSeen, ...] | None
    ms: int


class TestRunner(Protocol):
    """Runs a repository's tests on a fresh export of one snapshot.

    Callers can rely on this:

    - The tests run on an export of the snapshot with every path the
      job's rules protect as the base has it, in a wall that can write
      only that export and its own scratch, and reach no network but
      loopback when the rules allow it.
    - Nothing of the copy, the stage or the source is changed, and every
      process of the run is killed before `run` returns. One that outlives
      every kill keeps the run's folder from removal, since it could
      still write there, and `run` gives `could_not_run`, or `stopped`
      when it was cancelled.
    - `run` never raises for an expected failure. Anything that stops the
      command from running is `could_not_run`, with the reason as the
      tail. When its task is cancelled, it kills the command, removes its
      folder, and gives `stopped`.
    """

    async def run(self, job: TestJob) -> TestReport:
        """Run the job's tests, and say how they ended."""
        ...

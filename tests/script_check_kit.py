"""A script check over a test's own folders, so a check's script runs on Linux too.

Behind it is the executor with no wall, or the fake one. The real wall is
macOS's, and its rules for a check are tested in `test_wall.py`.
"""

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from lamplighter.adapters import CountingIds, FakeExecutor, SystemClock
from lamplighter.adapters.builtin_tools import ToolSettings
from lamplighter.adapters.builtin_tools.settings import command_env
from lamplighter.adapters.fake_executor import Answer
from lamplighter.adapters.script_check import ScriptCheck
from lamplighter.ports import Change, CheckRef, Executor, JobResult, ToolReads
from tests.direct_executor import DirectExecutor


def ref_of(name: str, script: bytes) -> CheckRef:
    """Give the ref that names `script` as the check `name`."""
    return CheckRef(name=name, hash=hashlib.sha256(script).hexdigest())


def result_of(
    reply: str = "made-up reply",
    *changes: Change,
    reads: tuple[ToolReads, ...] = (),
) -> JobResult:
    """Give a chat's first attempt with this reply, these changes and these reads."""
    return JobResult("session-1", "run-1", reply, changes, reads, None, 0)


@dataclass
class Folders:
    """The checks folder, the work folder, and the root of every check's scratch."""

    checks: Path
    work: Path
    scratch: Path
    walls: list[tuple[Executor, dict[str, str], str]] = field(
        default_factory=lambda: []
    )

    def put(self, name: str, script: bytes) -> CheckRef:
        """Write the script as the check `name`, and give its ref."""
        (self.checks / f"{name}.sh").write_bytes(script)
        return ref_of(name, script)

    def check(self, answer: Answer | None = None) -> ScriptCheck:
        """Give a script check that runs bash for real, or asks `answer`."""

        def wall(work: str, scratch: str) -> tuple[Executor, dict[str, str]]:
            executor: Executor = (
                DirectExecutor(Path(work), SystemClock())
                if answer is None
                else FakeExecutor(Path(work), answer)
            )
            env = command_env(_settings(work, scratch))
            self.walls.append((executor, env, scratch))
            return executor, env

        return ScriptCheck(
            str(self.checks),
            str(self.work),
            str(self.scratch),
            wall,
            CountingIds("check"),
        )


def folders_in(root: Path) -> Folders:
    """Make the three folders under `root`. The scratch root is left to the check."""
    made = Folders(root / "checks", root / "work", root / "check-scratch")
    made.checks.mkdir()
    made.work.mkdir()
    return made


def _settings(work: str, scratch: str) -> ToolSettings:
    return ToolSettings(
        work_dir=work,
        scratch_dir=scratch,
        shell_path="/usr/bin:/bin",
        shell_default_seconds=120,
        shell_max_seconds=600,
        output_cap_chars=30_000,
        fetch_max_bytes=5_242_880,
        fetch_seconds=30,
    )

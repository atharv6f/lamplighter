"""The TestRunner port's suite, on the wall runner and the fake."""

import asyncio
import dataclasses
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

from lamplighter.adapters import CountingIds, FakeWallProcesses, SystemClock
from lamplighter.adapters.in_memory import InMemoryTestRunner, InMemoryWorkspace
from lamplighter.adapters.test_runner import WallTestRunner
from lamplighter.ports import (
    CopyWall,
    Executor,
    TestJob,
    TestReport,
    TestRules,
)
from lamplighter.ports import (
    TestRunner as Runner,
)
from tests.contract.made_up_git import GIT
from tests.direct_executor import DirectExecutor
from tests.workspace_kit import CODE_RULES, NOW, REPOS, code_request, made, run, saved

# What each made-up command does, and what it prints.
SAYS_HELLO = "print('the made-up tests passed')"
EXITS_THREE = "import sys; print('a made-up failure'); sys.exit(3)"
SLEEPS = "import time; time.sleep(30)"
FLOODS = "import sys; sys.stdout.write('a' * 10_000 + 'b' * 10_000)"


def rules(code: str, seconds: int = 60) -> TestRules:
    """Give rules whose command runs `code` in this Python, with no recorder."""
    command = (sys.executable, "-c", code)
    return dataclasses.replace(CODE_RULES, command=command, seconds=seconds, record=())


@dataclass(frozen=True, slots=True)
class RunnerKind:
    """One adapter, and a job of a made-up repository's saved change for it.

    `job(rules)` gives a job on a saved snapshot of the copy. `left` lists
    the run folders and wall files still on disk, which a fake has none of.
    """

    runner: Runner
    job: Callable[[TestRules], TestJob]
    left: Callable[[], list[str]]


def _wall(root: Path) -> RunnerKind:
    workspace = InMemoryWorkspace(root / "copies", REPOS, {"shop": CODE_RULES})
    handle = made(run(workspace.create("w1", code_request(), NOW)))
    commit = saved(run(workspace.diff(handle.workspace_id, NOW))).commit
    assert commit is not None

    def walls(wall: CopyWall, loopback: bool) -> Executor:
        return DirectExecutor(Path(wall.work), SystemClock())

    (root / "scratches").mkdir()
    runner = WallTestRunner(
        str(root / "code"),
        str(root / "scratches"),
        workspace,
        walls,
        FakeWallProcesses(),
        "/made/up/uv",
        GIT,
        "/usr/bin:/bin",
        CountingIds("run"),
        SystemClock(),
    )

    def left() -> list[str]:
        places = [root / "code" / "checks", root / "code" / "walls", root / "scratches"]
        return sorted(
            str(p) for place in places if place.exists() for p in place.iterdir()
        )

    return RunnerKind(runner, lambda r: TestJob("w1", commit, r, ()), left)


def _fake(root: Path) -> RunnerKind:
    """The fake, answering each made-up command as the wall runner would."""

    def answer(job: TestJob) -> TestReport | None:
        code = job.rules.command[-1]
        if job.workspace_id != "w1":
            return TestReport("could_not_run", None, "No such workspace.", None, 1)
        if code == SAYS_HELLO:
            return TestReport("exited", 0, "the made-up tests passed\n", None, 5)
        if code == EXITS_THREE:
            return TestReport("exited", 3, "a made-up failure\n", None, 5)
        if code == FLOODS:
            return TestReport(
                "exited", 0, ("a" * 10_000 + "b" * 10_000)[-16_000:], None, 5
            )
        if code == SLEEPS and job.rules.seconds == 1:
            return TestReport("timed_out", None, "", None, 1000)
        return None

    return RunnerKind(
        InMemoryTestRunner(answer), lambda r: TestJob("w1", "c" * 40, r, ()), list
    )


@pytest.fixture(params=["wall", "fake"])
def kind(request: pytest.FixtureRequest, tmp_path: Path) -> RunnerKind:
    return {"wall": _wall, "fake": _fake}[request.param](tmp_path)


def test_tests_that_pass_exit_zero_with_their_output(kind: RunnerKind) -> None:
    report = run(kind.runner.run(kind.job(rules(SAYS_HELLO))))
    assert (report.ended, report.exit_code, report.seen) == ("exited", 0, None)
    assert "the made-up tests passed" in report.output_tail
    assert report.ms >= 0
    assert kind.left() == []


def test_tests_that_fail_give_their_own_exit_code(kind: RunnerKind) -> None:
    report = run(kind.runner.run(kind.job(rules(EXITS_THREE))))
    assert (report.ended, report.exit_code) == ("exited", 3)
    assert "a made-up failure" in report.output_tail
    assert kind.left() == []


def test_the_tail_is_the_last_sixteen_thousand_characters(kind: RunnerKind) -> None:
    report = run(kind.runner.run(kind.job(rules(FLOODS))))
    assert report.output_tail == "a" * 6_000 + "b" * 10_000


def test_tests_past_their_time_have_no_exit_code(kind: RunnerKind) -> None:
    report = run(kind.runner.run(kind.job(rules(SLEEPS, seconds=1))))
    assert (report.ended, report.exit_code) == ("timed_out", None)
    assert kind.left() == []


def test_a_job_on_no_workspace_could_not_run_and_says_why(kind: RunnerKind) -> None:
    job = dataclasses.replace(kind.job(rules(SAYS_HELLO)), workspace_id="none")
    report = run(kind.runner.run(job))
    assert (report.ended, report.exit_code, report.seen) == (
        "could_not_run",
        None,
        None,
    )
    assert report.output_tail != ""
    assert kind.left() == []


def test_a_cancelled_run_is_stopped_and_leaves_nothing(kind: RunnerKind) -> None:
    async def cancelled() -> TestReport:
        task = asyncio.ensure_future(kind.runner.run(kind.job(rules(SLEEPS))))
        await asyncio.sleep(0.5)
        task.cancel()
        return await task

    report = run(cancelled())
    assert (report.ended, report.exit_code, report.seen) == ("stopped", None, None)
    assert kind.left() == []

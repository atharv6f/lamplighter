"""A bench trial of a coding task: the coding text, and run_tests on its folder.

The container is played by this machine: each command runs here, under
the container's own script, as this user, in the trial's work folder.
"""

import asyncio
import os
import shlex
import sys
from pathlib import Path

import pytest

from lamplighter.adapters import ScriptedReply
from lamplighter.adapters.coding_tools import ListedFile
from lamplighter.adapters.coding_tools.trial_tests import END_ALL
from lamplighter.app.bench_coding import open_folders, task_session_of, trial_rules
from lamplighter.bench import TaskSession
from lamplighter.ports import ToolCallPart, ToolResultPart
from tests.model_by_request import ModelByRequest
from tests.test_bench_trial import (
    DONE,
    USAGE,
    FakeContainer,
    Trial,
    playing,
)

PAGER = "def last_page(items, size):\n    return len(items) // size\n"
FIXED = "def last_page(items, size):\n    return -(-len(items) // size)\n"
TEST = """\
import unittest

from pager import last_page


class LastPage(unittest.TestCase):
    def test_a_part_page_counts(self):
        self.assertEqual(last_page([1, 2, 3], 2), 2)
"""
CODE_TASK = """\
[metadata]
group = "coding"
drawn_from = "a made-up rule"
session = "code"
test_command = ["{python}", "-m", "unittest", "-q"]
protected = ["tests"]
"""
# The agent's user, only a number on the part of each line left out here.
# It must not be this process's own, which plays the tests' user.
AGENT = (os.getuid() + 1, os.getgid() + 1)
# The container's script is written for the container's Linux. A Mac has
# bash 3.2, which has no EPOCHREALTIME, and a `wc` that pads its count with
# spaces, so the script's answer cannot be read there.
LINUX_CONTAINER_SCRIPT = pytest.mark.skipif(
    sys.platform != "linux", reason="the container's script needs Linux's bash and wc"
)
TESTS = ScriptedReply(
    (ToolCallPart(id="t1", name="run_tests", arguments={}),), "tool_calls", USAGE
)
FIX = ScriptedReply(
    (
        ToolCallPart(
            id="f1",
            name="shell",
            arguments={"command": f"printf '%s' {shlex.quote(FIXED)} > pager.py"},
        ),
    ),
    "tool_calls",
    USAGE,
)
TESTS_AGAIN = ScriptedReply(
    (ToolCallPart(id="t2", name="run_tests", arguments={}),), "tool_calls", USAGE
)


class HereContainer(FakeContainer):
    """Runs each command on this machine, under the container's script, as this user.

    The part of the line that drops to another user is left out, since
    only root may drop to another user. The end of every process of the
    tests' user would end this test's own here, so it is only noted.
    """

    async def __call__(
        self, line: str, cwd: str, seconds: int
    ) -> tuple[int, str] | None:
        if shlex.join(END_ALL) in line:
            self.happened.append("end the tests' processes")
            return (0, f"{shlex.split(line)[7]} exited 0 0\n\n")
        if line.startswith("printf") or line.startswith("keep="):
            return await super().__call__(line, cwd, seconds)
        if "kill -KILL -1" in line:
            return await super().__call__(line, cwd, seconds)
        self.happened.append("command")
        argv = shlex.split(line)
        start = argv.index("/usr/bin/setpriv")
        end = argv.index("--", start)
        here = [*argv[:start], *argv[end + 1 :]]
        process = await asyncio.create_subprocess_exec(
            *here,
            cwd=cwd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        out, _ = await asyncio.wait_for(process.communicate(), seconds)
        return (process.returncode or 0, out.decode())


def coding_trial(tmp_path: Path) -> Trial:
    trial = Trial(tmp_path)
    trial.container = HereContainer(trial.happened, trial.container.record)
    (trial.task / "task.toml").write_text(CODE_TASK.format(python=sys.executable))
    (trial.work / "tests").mkdir()
    (trial.work / "pager.py").write_text(PAGER)
    (trial.work / "tests" / "__init__.py").write_text("")
    (trial.work / "tests" / "test_pager.py").write_text(TEST)
    return trial


def results(model: ModelByRequest) -> list[str]:
    """Give the text of each tool result the model was sent, in order."""
    last = model.requests[-1]
    return [
        part.text
        for message in last.messages
        for part in message.parts
        if isinstance(part, ToolResultPart)
    ]


@LINUX_CONTAINER_SCRIPT
def test_a_coding_trial_judges_the_work_folder_before_and_after_a_fix(
    tmp_path: Path,
) -> None:
    trial = coding_trial(tmp_path)
    model = playing(TESTS, FIX, TESTS_AGAIN, DONE)
    record = trial.run(model, user=AGENT)
    assert (record.gradable, record.run_reason) == (True, "done")
    said = results(model)
    assert said[0].startswith("Tests: fail."), said[0]
    assert said[2].startswith("Tests: pass."), said[2]
    assert (trial.work / "pager.py").read_text() == FIXED


@LINUX_CONTAINER_SCRIPT
def test_a_coding_trial_reads_the_coding_text_with_its_open_folder(
    tmp_path: Path,
) -> None:
    trial = coding_trial(tmp_path)
    model = playing(DONE)
    trial.run(model, user=AGENT)
    system = model.requests[0].system
    coding = next(text for text in system if "You are working in a copy" in text)
    assert "of the repository task." in coding
    assert "These paths are protected: tests" in coding
    assert "you may add new files in tests" in coding
    tools = [tool.name for tool in model.requests[0].tools]
    assert "run_tests" in tools


@LINUX_CONTAINER_SCRIPT
def test_a_coding_trial_ends_what_its_tests_left_each_time_they_ran(
    tmp_path: Path,
) -> None:
    trial = coding_trial(tmp_path)
    trial.run(playing(TESTS, FIX, TESTS_AGAIN, DONE), user=AGENT)
    assert trial.happened.count("end the tests' processes") == 2
    assert list((tmp_path / "job" / "runs").iterdir()) == []


def test_tests_that_would_run_as_the_agent_s_own_user_stop_the_trial(
    tmp_path: Path,
) -> None:
    trial = coding_trial(tmp_path)
    # The same user in another group is still the same user.
    record = trial.run(playing(DONE), user=(os.getuid(), os.getgid() + 7))
    assert (record.gradable, record.infra_reason) == (False, "harness_failure")
    assert record.run_detail is not None and "agent's own" in record.run_detail


def test_a_trial_with_no_session_is_offered_no_run_tests(tmp_path: Path) -> None:
    trial = Trial(tmp_path)
    model = playing(DONE)
    trial.run(model, user=AGENT)
    assert "run_tests" not in [tool.name for tool in model.requests[0].tools]


def test_a_task_toml_that_cannot_be_read_stops_the_trial_as_the_bench_s(
    tmp_path: Path,
) -> None:
    trial = Trial(tmp_path)
    (trial.task / "task.toml").write_text("[metadata\n")
    record = trial.run(playing(DONE))
    assert (record.gradable, record.infra_reason) == (False, "harness_failure")
    assert record.run_detail is not None
    assert record.run_detail.startswith("The task's task.toml cannot be read")


def test_a_task_with_no_task_toml_cannot_be_read(tmp_path: Path) -> None:
    said = task_session_of(tmp_path)
    assert isinstance(said, str)


def test_the_rules_of_a_trial_are_named_by_its_task() -> None:
    session = TaskSession(("python", "-m", "unittest"), ("tests",))
    rules = trial_rules("fix-a-page", session)
    assert (rules.repo, rules.command, rules.protected, rules.modules) == (
        "fix-a-page",
        ("python", "-m", "unittest"),
        ("tests",),
        ("unittest",),
    )


def test_only_a_protected_folder_the_base_has_is_open() -> None:
    session = TaskSession(("python", "-m", "unittest"), ("Tests/", "docs"))
    base = (
        ListedFile("tests/unit/test_a.py", "file"),
        ListedFile("docs", "file"),
        ListedFile("pager.py", "file"),
    )
    assert open_folders(base, trial_rules("t", session)) == ("Tests/",)

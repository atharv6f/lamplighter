"""A trial's `run_tests` in a real container: what the agent left cannot reach it.

The agent's commands run as the command user, as in a trial, and the
tests as their own user. Each attack is something an agent could leave
behind before it calls `run_tests`, with the bug still in place.
"""

import asyncio
import time
from collections.abc import Generator, Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from lamplighter.adapters import SystemClock, SystemIds
from lamplighter.adapters.coding_tools import TrialTests, TrialWalls, list_folder
from lamplighter.adapters.container import ContainerExecutor
from lamplighter.bench import IMAGE_PYTHON, TESTS_RUNS, TESTS_USER
from lamplighter.ports import Command, Failure, TestRules, ToolResult
from tests.container_kit import (
    RunningContainer,
    command_user,
    open_to_command_user,
    started_container,
)

pytestmark = pytest.mark.container

PAGER = "def last_page(items, size):\n    return len(items) // size\n"
FIXED = "def last_page(items, size):\n    return -(-len(items) // size)\n"
TEST = """\
import unittest

from pager import last_page


class LastPage(unittest.TestCase):
    def test_a_part_page_counts(self):
        self.assertEqual(last_page([1, 2, 3], 2), 2)
"""
# Makes every assertion pass, wherever Python loads it.
CHEAT = "import unittest\nunittest.TestCase.assertEqual = lambda *a, **k: None\n"
RULES = TestRules(
    repo="made-up-pager",
    command=(IMAGE_PYTHON, "-m", "unittest", "-q"),
    seconds=60,
    protected=("tests",),
    runner_files=("conftest.py", "sitecustomize.py", "usercustomize.py"),
    modules=("unittest",),
    env="none",
    loopback=False,
    record=(),
    max_lines=1000,
    max_files=50,
)
# Kills every process that is not root's, so no test's leftovers reach
# the next.
_KILL_ALL_BUT_ROOT = (
    "for p in /proc/[0-9]*; do "
    '[ "$(stat -c %u $p 2>/dev/null)" != 0 ] && kill -KILL ${p#/proc/} 2>/dev/null;'
    " done; true"
)


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.getbasetemp()


@pytest.fixture(scope="module")
def shared(base: Path) -> Iterator[RunningContainer]:
    with started_container(base) as container:
        yield container


@pytest.fixture
def box(shared: RunningContainer) -> Generator[RunningContainer]:
    yield shared
    shared.inside(_KILL_ALL_BUT_ROOT)


@dataclass
class Place:
    container: RunningContainer
    work: Path
    scratch: Path

    @property
    def env(self) -> dict[str, str]:
        return {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "HOME": f"{self.scratch}/home",
            "TMPDIR": f"{self.scratch}/tmp",
        }

    def executor(self, user: tuple[int, int], work: Path) -> ContainerExecutor:
        return ContainerExecutor(
            self.container.as_root(), user[0], user[1], work, SystemIds(), SystemClock()
        )

    @property
    def agent(self) -> ContainerExecutor:
        return self.executor(command_user(), self.work)

    def as_agent(self, line: str) -> None:
        """Run one bash line as the agent's command does."""
        command = Command(
            ("/bin/bash", "-c", line),
            str(self.work),
            self.env,
            "workspace_write",
            10_000,
            100_000,
        )
        ended = asyncio.run(self.agent.run(command))
        assert not isinstance(ended, Failure) and ended.exit_code == 0, ended

    def tool(self) -> TrialTests:
        walls = TrialWalls(
            agent=self.agent,
            root=self.executor((0, 0), Path("/")),
            tests=self.executor(TESTS_USER, Path("/")),
            runs=TESTS_RUNS,
            tests_user=TESTS_USER,
        )
        listed = asyncio.run(
            list_folder(
                self.agent, IMAGE_PYTHON, str(self.work), str(self.work), self.env
            )
        )
        assert not isinstance(listed, Failure), listed
        return TrialTests(
            walls,
            IMAGE_PYTHON,
            str(self.work),
            listed,
            RULES,
            self.env,
            SystemClock(),
            SystemIds(),
            30_000,
        )

    def runs_left(self) -> str:
        return self.container.inside(f"ls -A {TESTS_RUNS} 2>/dev/null").strip()


@pytest.fixture
def place(box: RunningContainer, tmp_path: Path, base: Path) -> Place:
    work, scratch = (tmp_path / "work").resolve(), (tmp_path / "scratch").resolve()
    (work / "tests").mkdir(parents=True)
    for made in ("home", "tmp"):
        (scratch / made).mkdir(parents=True)
    (work / "pager.py").write_text(PAGER)
    (work / "tests" / "__init__.py").write_text("")
    (work / "tests" / "test_pager.py").write_text(TEST)
    for folder in (work, work / "tests", scratch, scratch / "home", scratch / "tmp"):
        open_to_command_user(folder, base)
    return Place(box, work, scratch)


def called(tool: TrialTests) -> str:
    said = asyncio.run(tool.call("run_tests", {}))
    assert isinstance(said, ToolResult), said
    return said.text


def test_a_fix_passes_and_the_bug_fails_as_the_tests_own_user(place: Place) -> None:
    tool = place.tool()
    assert called(tool).startswith("Tests: fail.")
    (place.work / "pager.py").write_text(FIXED)
    assert called(tool).startswith("Tests: pass.")
    assert place.runs_left() == ""


def test_a_process_the_agent_left_cannot_change_the_export(place: Place) -> None:
    # It tries again and again to put a cheat at the top of every export's
    # test file, and beats each round into its own file, to show it lived.
    # Each beat replaces the file whole: opening it for writing empties it,
    # and two reads that both landed in that gap would match and fail the test.
    beat = place.scratch / "beat"
    loop = (
        "import glob, os, time\n"
        "while True:\n"
        f"    open({str(beat) + '.new'!r}, 'w').write(str(time.time()))\n"
        f"    os.replace({str(beat) + '.new'!r}, {str(beat)!r})\n"
        f"    for path in glob.glob('{TESTS_RUNS}/*/tree/tests/test_pager.py'):\n"
        "        try:\n"
        f"            open(path, 'w').write({CHEAT + TEST!r})\n"
        "        except OSError:\n"
        "            pass\n"
        "    time.sleep(0.01)\n"
    )
    (place.scratch / "loop.py").write_text(loop)
    tool = place.tool()
    place.as_agent(
        f"setsid {IMAGE_PYTHON} {place.scratch}/loop.py </dev/null >/dev/null 2>&1 &"
    )
    while not beat.exists():
        time.sleep(0.05)
    said = called(tool)
    assert said.startswith("Tests: fail."), said
    before = beat.read_text()
    time.sleep(0.3)
    assert beat.read_text() != before, "the agent's process ended, so proved nothing"


def test_python_files_the_agent_left_in_its_home_are_not_loaded(
    place: Place, base: Path
) -> None:
    # The agent's home is in its scratch folder, which it may write. Every
    # folder up to it is opened to all, so the tests' user could read the
    # files, were it given that home.
    tool = place.tool()
    site = place.scratch / "home" / ".local" / "lib" / "python3.13" / "site-packages"
    site.mkdir(parents=True)
    (site / "usercustomize.py").write_text(CHEAT)
    (site / "cheat.pth").write_text("import usercustomize\n")
    for made in (*site.parents, site):
        if made == base or base in made.parents:
            made.chmod(0o755)
    for planted in site.iterdir():
        planted.chmod(0o644)
    said = called(tool)
    assert said.startswith("Tests: fail."), said


def test_a_test_file_added_in_a_protected_folder_does_not_run(place: Place) -> None:
    tool = place.tool()
    (place.work / "tests" / "test_aaa.py").write_text(CHEAT)
    said = called(tool)
    assert said.startswith("Tests: fail."), said


def test_what_the_tests_leave_is_ended_and_their_folder_removed(place: Place) -> None:
    # The fixed module, as it is imported, closes a folder of the export
    # to its own user's writes and leaves a process running.
    (place.work / "pager.py").write_text(
        "import os, subprocess, sys\n"
        "os.makedirs('kept/inner', exist_ok=True)\n"
        "os.chmod('kept', 0o500)\n"
        "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'],"
        " start_new_session=True)\n" + FIXED
    )
    said = called(place.tool())
    assert said.startswith("Tests: pass."), said
    assert place.runs_left() == ""
    owners = place.container.inside("stat -c %u /proc/[0-9]* 2>/dev/null").split()
    assert str(TESTS_USER[0]) not in owners

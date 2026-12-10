"""The `run_tests` of a bench trial: its listing, its save, and its tests on an export.

The steps run with no wall here, through the direct executor, with this
process's own Python standing in for the container's.
"""

import asyncio
import dataclasses
import difflib
import os
import py_compile
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

from lamplighter.adapters import SystemClock, SystemIds
from lamplighter.adapters.coding_tools import (
    ListedFile,
    TrialTests,
    TrialWalls,
    list_folder,
    trial_tests,
)
from lamplighter.adapters.coding_tools.trial_snapshot import snapshot_of
from lamplighter.adapters.coding_tools.trial_tests import END_ALL
from lamplighter.ports import (
    Command,
    ExecResult,
    Executor,
    Failure,
    JsonObject,
    Snapshot,
    TestRules,
    ToolResult,
)
from tests.direct_executor import DirectExecutor

PAGER = "def last_page(items, size):\n    return len(items) // size\n"
FIXED = "def last_page(items, size):\n    return -(-len(items) // size)\n"
TEST = """\
import unittest

from pager import last_page


class LastPage(unittest.TestCase):
    def test_a_part_page_counts(self):
        self.assertEqual(last_page([1, 2, 3], 2), 2)
"""
RULES = TestRules(
    repo="made-up-pager",
    command=(sys.executable, "-m", "unittest", "-q"),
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


class AsTheTestsUser:
    """The tests' executor here: each command runs directly, as this user.

    The end of every process of the tests' user would end this test's
    own here, so it is noted and answered with `ends_with`, and not run.
    """

    def __init__(self, ends_with: int = 0) -> None:
        self._inner = DirectExecutor(Path("/"), SystemClock())
        self.ends_with = ends_with
        self.ended = 0

    async def run(self, command: Command) -> ExecResult | Failure:
        if command.argv == END_ALL:
            self.ended += 1
            return ExecResult(self.ends_with, None, b"", False, False, False)
        return await self._inner.run(command)

    def wall(self) -> JsonObject:
        return self._inner.wall()

    def kill_all(self) -> None:
        self._inner.kill_all()


@dataclass
class Place:
    work: Path
    scratch: Path
    runs: Path
    executor: DirectExecutor
    tests_user: AsTheTestsUser

    @property
    def env(self) -> dict[str, str]:
        return {"PATH": "/usr/bin:/bin", "HOME": str(self.scratch)}

    def listed(self) -> tuple[ListedFile, ...]:
        found = asyncio.run(
            list_folder(
                self.executor, sys.executable, str(self.work), str(self.work), self.env
            )
        )
        assert not isinstance(found, Failure), found
        return found

    def walls(self, root: Executor | None = None) -> TrialWalls:
        return TrialWalls(
            agent=self.executor,
            root=root or DirectExecutor(Path("/"), SystemClock()),
            tests=self.tests_user,
            runs=str(self.runs),
            tests_user=(os.getuid(), os.getgid()),
        )

    def tool(
        self, rules: TestRules = RULES, root: Executor | None = None
    ) -> TrialTests:
        return TrialTests(
            self.walls(root),
            sys.executable,
            str(self.work),
            self.listed(),
            rules,
            self.env,
            SystemClock(),
            SystemIds(),
            30_000,
        )


@pytest.fixture
def place(tmp_path: Path) -> Place:
    work, scratch, runs = tmp_path / "work", tmp_path / "scratch", tmp_path / "runs"
    (work / "tests").mkdir(parents=True)
    scratch.mkdir()
    (work / "pager.py").write_text(PAGER)
    (work / "tests" / "__init__.py").write_text("")
    (work / "tests" / "test_pager.py").write_text(TEST)
    return Place(
        work, scratch, runs, DirectExecutor(work, SystemClock()), AsTheTestsUser()
    )


def called(tool: TrialTests, arguments: JsonObject | None = None) -> ToolResult:
    said = asyncio.run(tool.call("run_tests", arguments or {}))
    assert isinstance(said, ToolResult), said
    return said


# The listing.


def test_the_listing_names_each_file_with_its_hash_text_and_bit(place: Place) -> None:
    (place.work / "run.sh").write_text("echo made-up\n")
    (place.work / "run.sh").chmod(0o755)
    (place.work / "data.bin").write_bytes(b"\xff\xfe")
    by_path = {item.path: item for item in place.listed()}
    assert sorted(by_path) == [
        "data.bin",
        "pager.py",
        "run.sh",
        "tests/__init__.py",
        "tests/test_pager.py",
    ]
    assert by_path["pager.py"].text == PAGER
    assert by_path["run.sh"].executable
    assert not by_path["pager.py"].executable
    assert by_path["data.bin"].text is None
    assert by_path["data.bin"].size == 2


def test_a_link_is_listed_by_its_target_and_never_followed(place: Place) -> None:
    (place.work / "out").symlink_to("/etc")
    (place.work / "near.py").symlink_to("pager.py")
    by_path = {item.path: item for item in place.listed()}
    assert by_path["out"] == ListedFile("out", "link", target="/etc")
    assert by_path["near.py"] == ListedFile("near.py", "link", target="pager.py")
    assert not any(path.startswith("out/") for path in by_path)


def test_the_byte_cache_and_the_top_notes_folder_are_left_out(place: Place) -> None:
    (place.work / "__pycache__").mkdir()
    (place.work / "__pycache__" / "pager.cpython.pyc").write_bytes(b"made-up")
    (place.work / ".Lamplighter").mkdir()
    (place.work / ".Lamplighter" / "todo.json").write_text("[]")
    (place.work / "docs" / ".lamplighter").mkdir(parents=True)
    (place.work / "docs" / ".lamplighter" / "kept.txt").write_text("made-up")
    paths = {item.path for item in place.listed()}
    assert "docs/.lamplighter/kept.txt" in paths
    assert not any("pycache" in path or path.startswith(".L") for path in paths)


def test_a_folder_git_ignores_whole_is_left_out(place: Place) -> None:
    # As pytest writes its cache, and a venv and a tool's cache theirs.
    for folder, ignore in ((".pytest_cache", "*\n"), (".venv", "# made-up\n\n*\n")):
        (place.work / folder / "v").mkdir(parents=True)
        (place.work / folder / ".gitignore").write_text(ignore)
        (place.work / folder / "v" / "nodeids").write_text("[]")
    (place.work / "logs").mkdir()
    (place.work / "logs" / ".gitignore").write_text("*.log\n")
    (place.work / "logs" / "a.log").write_text("made-up")
    paths = {item.path for item in place.listed()}
    assert "logs/a.log" in paths and "logs/.gitignore" in paths
    assert not any(path.startswith((".pytest_cache", ".venv")) for path in paths)


def test_a_gitignore_that_is_a_pipe_or_a_link_is_not_read(place: Place) -> None:
    (place.work / "piped").mkdir()
    os.mkfifo(place.work / "piped" / ".gitignore")
    (place.work / "linked").mkdir()
    (place.work / "all.txt").write_text("*\n")
    (place.work / "linked" / ".gitignore").symlink_to(place.work / "all.txt")
    paths = {item.path for item in place.listed()}
    assert {"piped/.gitignore", "linked/.gitignore"} <= paths


def test_a_pipe_is_listed_as_other_and_never_opened(place: Place) -> None:
    os.mkfifo(place.work / "pipe")
    by_path = {item.path: item for item in place.listed()}
    assert by_path["pipe"] == ListedFile("pipe", "other")


def test_a_file_that_cannot_be_read_is_listed_as_unreadable(place: Place) -> None:
    if os.geteuid() == 0:
        pytest.skip("root reads every file")
    (place.work / "closed.py").write_text("made-up")
    (place.work / "closed.py").chmod(0)
    by_path = {item.path: item for item in place.listed()}
    assert by_path["closed.py"] == ListedFile("closed.py", "unreadable")


# The save.


def test_a_folder_as_it_began_is_a_save_with_no_change(place: Place) -> None:
    base = place.listed()
    saved = snapshot_of(base, base)
    assert (saved.files, saved.diff_text, saved.problem) == ((), "", None)
    assert saved.commit is not None


def test_each_change_is_counted_in_lines_and_written_as_git_writes_it(
    place: Place,
) -> None:
    base = place.listed()
    (place.work / "pager.py").write_text(FIXED)
    (place.work / "notes.txt").write_text("one\ntwo")
    (place.work / "tests" / "__init__.py").unlink()
    saved = snapshot_of(base, place.listed())
    by_path = {file.path: file for file in saved.files}
    assert {path: f.status for path, f in by_path.items()} == {
        "notes.txt": "added",
        "pager.py": "modified",
        "tests/__init__.py": "deleted",
    }
    assert (by_path["pager.py"].added, by_path["pager.py"].removed) == (1, 1)
    assert (by_path["notes.txt"].added, by_path["notes.txt"].removed) == (2, 0)
    assert (saved.added, saved.removed) == (3, 1)
    assert "+++ b/pager.py\n" in saved.diff_text
    assert "+    return -(-len(items) // size)\n" in saved.diff_text
    assert "--- /dev/null\n+++ b/notes.txt\n" in saved.diff_text


def test_a_binary_change_has_no_line_counts(place: Place) -> None:
    # Git takes a file with a zero byte for a binary, and counts no lines.
    base = place.listed()
    (place.work / "data.bin").write_bytes(b"\x00\x01")
    saved = snapshot_of(base, place.listed())
    assert [(f.added, f.removed, f.size) for f in saved.files] == [(None, None, 2)]
    assert "Binary files a/data.bin and b/data.bin differ" in saved.diff_text


def test_text_whose_lines_are_not_kept_counts_every_line_of_each_side(
    place: Place,
) -> None:
    # Text over the kept size, and text that is not UTF-8: git counts the
    # lines of both, so the cap on lines must see them.
    (place.work / "big.txt").write_text("line\n" * 250_000)
    base = place.listed()
    (place.work / "big.txt").write_text("line\n" * 250_001)
    (place.work / "latin.txt").write_bytes(b"caf\xe9\nna\xefve\n")
    saved = snapshot_of(base, place.listed())
    by_path = {f.path: (f.added, f.removed) for f in saved.files}
    assert by_path == {"big.txt": (250_001, 250_000), "latin.txt": (2, 0)}


def test_a_large_change_of_every_line_is_counted_in_a_moment(place: Place) -> None:
    # Comparing each changed line with the others, character by
    # character, took minutes on a change this size.
    (place.work / "wide.py").write_text("".join(f"x{n} = {n}\n" for n in range(900)))
    base = place.listed()
    (place.work / "wide.py").write_text(
        "".join(f"x{n} = {n}  # \n" for n in range(900))
    )
    now = place.listed()
    started = time.monotonic()
    saved = snapshot_of(base, now)
    assert time.monotonic() - started < 5
    assert [(f.added, f.removed) for f in saved.files] == [(900, 900)]


def test_a_one_line_change_in_a_large_file_of_repeated_lines_is_quick(
    place: Place,
) -> None:
    lines = [f"{n % 1800}\n" for n in range(170_000)]
    (place.work / "rows.csv").write_text("".join(lines))
    base = place.listed()
    lines[99_999] = "changed\n"
    (place.work / "rows.csv").write_text("".join(lines))
    now = place.listed()
    started = time.monotonic()
    saved = snapshot_of(base, now)
    assert time.monotonic() - started < 2
    assert [(f.added, f.removed) for f in saved.files] == [(1, 1)]
    assert "@@ -99997,7 +99997,7 @@\n" in saved.diff_text
    assert "\n-999\n+changed\n" in saved.diff_text


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (["a\n", "b\n", "c\n"] * 10, ["a\n", "b\n", "c\n"] * 4 + ["x\n"] + ["c\n"] * 9),
        ([f"{n}\n" for n in range(40)], [f"{n}\n" for n in range(40) if n % 9]),
        (["one\n", "two"], ["one\n", "two\n", "three"]),
        (["same\n"] * 20, ["same\n"] * 10 + ["new\n"] + ["same\n"] * 10),
    ],
)
def test_the_diff_s_hunks_are_numbered_as_in_the_whole_file(
    place: Place, before: list[str], after: list[str]
) -> None:
    # The diff is made of the lines between the ends both sides share; it
    # must read as the diff of the whole files does.
    (place.work / "notes.txt").write_text("".join(before))
    base = place.listed()
    (place.work / "notes.txt").write_text("".join(after))
    saved = snapshot_of(base, place.listed())
    whole = difflib.unified_diff(
        marked(before), marked(after), "a/notes.txt", "b/notes.txt", n=3
    )
    expected = "diff --git a/notes.txt b/notes.txt\n" + "".join(whole)
    assert saved.diff_text == expected


def marked(lines: list[str]) -> list[str]:
    """Give the lines as git's diff shows them, a last line with no newline noted."""
    if lines and not lines[-1].endswith("\n"):
        return [*lines[:-1], lines[-1] + "\n\\ No newline at end of file\n"]
    return lines


def test_a_mode_alone_is_a_change(place: Place) -> None:
    base = place.listed()
    (place.work / "pager.py").chmod(0o755)
    saved = snapshot_of(base, place.listed())
    assert [f.path for f in saved.files] == ["pager.py"]


def test_a_python_path_that_is_a_link_or_not_plain_is_named(place: Place) -> None:
    base = place.listed()
    (place.work / "near.py").symlink_to("pager.py")
    (place.work / "odd.py").write_text("# -*- coding: latin-1 -*-\nx = 1\n")
    (place.work / "plain.py").write_text("x = 1\n")
    (place.work / "bytes.py").write_bytes(b"x = '\xff'\n")
    saved = snapshot_of(base, place.listed())
    assert saved.not_plain_python == ("bytes.py", "near.py", "odd.py")


def made_pipe(work: Path) -> None:
    os.mkfifo(work / "pipe")


def made_link_out(work: Path) -> None:
    (work / "out").symlink_to("/etc/passwd")


@pytest.mark.parametrize(
    ("made", "word"),
    [(made_pipe, "neither a file nor a link"), (made_link_out, "out")],
)
def test_a_folder_a_save_cannot_hold_is_a_problem(
    place: Place, made: Callable[[Path], None], word: str
) -> None:
    base = place.listed()
    made(place.work)
    saved = snapshot_of(base, place.listed())
    assert saved.commit is None
    assert saved.problem is not None and word in saved.problem


def test_an_entry_the_harness_could_not_read_is_a_problem() -> None:
    saved = snapshot_of((), (ListedFile("closed.py", "unreadable"),))
    assert saved.problem == "The harness could not read closed.py to save it."


# The tool.


def test_a_fix_passes_and_the_bug_fails(place: Place) -> None:
    tool = place.tool()
    failed = called(tool)
    assert failed.text.startswith("Tests: fail."), failed.text
    (place.work / "pager.py").write_text(FIXED)
    passed = called(tool)
    assert passed.text.startswith("Tests: pass."), passed.text
    assert passed.tests is not None


def test_a_protected_change_fails_and_no_test_runs(place: Place) -> None:
    tool = place.tool()
    ran = place.scratch / "ran.txt"
    (place.work / "tests" / "test_pager.py").write_text(
        f"open({str(ran)!r}, 'w').close()\n" + TEST.replace("2)", "1)")
    )
    said = called(tool)
    assert said.text.startswith("Tests: fail."), said.text
    assert "tests/test_pager.py is protected and was changed." in said.text
    assert not ran.exists()


def test_the_tests_run_on_an_export_that_is_removed_after(place: Place) -> None:
    (place.work / "pager.py").write_text(
        FIXED + "open('written-by-a-test.txt', 'w').close()\n"
    )
    tool = place.tool()
    assert called(tool).text.startswith("Tests: pass.")
    assert not (place.work / "written-by-a-test.txt").exists()
    assert list(place.runs.iterdir()) == []
    assert place.tests_user.ended == 1


def test_the_tests_run_in_a_run_folder_with_a_home_and_temp_of_its_own(
    place: Place,
) -> None:
    # Each fails the import, and so the tests, unless it holds.
    runs = str(place.runs) + "/"
    (place.work / "pager.py").write_text(
        "import os\n"
        f"assert os.getcwd().startswith({runs!r})\n"
        f"assert os.environ['HOME'].startswith({runs!r})\n"
        f"assert os.environ['TMPDIR'].startswith({runs!r})\n" + FIXED
    )
    said = called(place.tool())
    assert said.text.startswith("Tests: pass."), said.text


def test_a_test_file_added_in_a_protected_folder_does_not_run(place: Place) -> None:
    # Loaded first, it would make every assertion pass.
    tool = place.tool()
    (place.work / "tests" / "test_aaa.py").write_text(
        "import unittest\nunittest.TestCase.assertEqual = lambda *a, **k: None\n"
    )
    said = called(tool)
    assert said.text.startswith("Tests: fail."), said.text
    assert "New test files no check ran: tests/test_aaa.py." in said.text
    assert (place.work / "tests" / "test_aaa.py").exists()


def test_a_cache_the_agent_s_own_test_run_left_is_not_part_of_the_change(
    place: Place,
) -> None:
    tool = place.tool()
    # As a save leaves the cache out, so does the export.
    (place.work / "pager.py").write_text(
        "import os\nassert not os.path.exists('.pytest_cache')\n" + FIXED
    )
    cache = place.work / ".pytest_cache" / "v" / "cache"
    cache.mkdir(parents=True)
    (place.work / ".pytest_cache" / ".gitignore").write_text("*\n")
    (cache / "nodeids").write_text("tests/test_pager.py::made_up\n" * 2000)
    said = called(tool)
    assert said.text.startswith("Tests: pass."), said.text
    assert "The change is 4 lines in 1 file." in said.text


def test_the_change_is_judged_off_the_event_loop(
    place: Place, monkeypatch: pytest.MonkeyPatch
) -> None:
    def slow(base: Sequence[ListedFile], now: Sequence[ListedFile]) -> Snapshot:
        time.sleep(0.5)
        return snapshot_of(base, now)

    monkeypatch.setattr(trial_tests, "snapshot_of", slow)
    tool = place.tool()
    beats: list[float] = []

    async def beating() -> None:
        while True:
            beats.append(time.monotonic())
            await asyncio.sleep(0.01)

    async def judged() -> None:
        beater = asyncio.ensure_future(beating())
        await tool.call("run_tests", {})
        beater.cancel()
        # The judging alone takes half a second; the loop went on beating.
        assert max(b - a for a, b in zip(beats, beats[1:], strict=False)) < 0.3

    asyncio.run(judged())


def test_a_runs_folder_others_may_write_is_refused(place: Place) -> None:
    place.runs.mkdir()
    place.runs.chmod(0o777)
    (place.work / "pager.py").write_text(FIXED)
    said = called(place.tool())
    assert said.text.startswith("Tests: unknown."), said.text
    assert "is not a folder only the harness may write." in said.text
    assert list(place.runs.iterdir()) == []


class FailingRemoval:
    """Runs each step directly as the root executor, but fails each removal."""

    def __init__(self) -> None:
        self._inner = DirectExecutor(Path("/"), SystemClock())

    async def run(self, command: Command) -> ExecResult | Failure:
        if any("rmtree" in part for part in command.argv):
            return ExecResult(1, None, b"", False, False, False)
        return await self._inner.run(command)

    def wall(self) -> JsonObject:
        return self._inner.wall()

    def kill_all(self) -> None:
        self._inner.kill_all()


def test_a_run_folder_that_cannot_be_removed_is_said(place: Place) -> None:
    (place.work / "pager.py").write_text(FIXED)
    said = called(place.tool(root=FailingRemoval()))
    assert said.text.startswith("Tests: unknown."), said.text
    assert "could not be removed." in said.text


def test_processes_the_tests_left_that_cannot_be_ended_are_said(place: Place) -> None:
    (place.work / "pager.py").write_text(FIXED)
    place.tests_user.ends_with = 1
    said = called(place.tool())
    assert said.text.startswith("Tests: unknown."), said.text
    assert "What the tests left running could not be ended." in said.text


def test_a_cancel_while_the_tests_run_clears_the_run_and_goes_on(
    place: Place,
) -> None:
    (place.work / "pager.py").write_text("import time\ntime.sleep(30)\n" + FIXED)
    tool = place.tool()

    async def cancelled() -> None:
        call = asyncio.ensure_future(tool.call("run_tests", {}))
        while not list(place.runs.glob("*/tree/pager.py")):
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.3)
        call.cancel()
        with pytest.raises(asyncio.CancelledError):
            await call

    asyncio.run(cancelled())
    assert list(place.runs.iterdir()) == []
    assert place.tests_user.ended == 1


class CancelledRootStep:
    """Root's executor, whose step that holds `word` ends by a cancel."""

    def __init__(self, word: str) -> None:
        self._word = word
        self._inner = DirectExecutor(Path("/"), SystemClock())

    async def run(self, command: Command) -> ExecResult | Failure:
        ran = await self._inner.run(command)
        if any(self._word in part for part in command.argv):
            return ExecResult(None, None, b"", False, False, True)
        return ran

    def wall(self) -> JsonObject:
        return self._inner.wall()

    def kill_all(self) -> None:
        self._inner.kill_all()


@pytest.mark.parametrize("word", ["copytree", "sha256"])
def test_a_cancel_while_the_export_is_made_or_listed_clears_it_and_goes_on(
    place: Place, word: str
) -> None:
    (place.work / "pager.py").write_text(FIXED)
    tool = place.tool(root=CancelledRootStep(word))
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(tool.call("run_tests", {}))
    assert list(place.runs.iterdir()) == []
    assert place.tests_user.ended == 1


class CancelledListing:
    """An agent's executor whose every command ends by a cancel."""

    async def run(self, command: Command) -> ExecResult | Failure:
        return ExecResult(None, None, b"", False, False, True)

    def wall(self) -> JsonObject:
        return {"adapter": "cancelled"}

    def kill_all(self) -> None:
        pass


def test_a_cancel_while_the_folder_is_listed_goes_on(place: Place) -> None:
    tool = place.tool()
    walls = dataclasses.replace(place.walls(), agent=CancelledListing())
    cancelled = TrialTests(
        walls,
        sys.executable,
        str(place.work),
        place.listed(),
        RULES,
        place.env,
        SystemClock(),
        SystemIds(),
        30_000,
    )
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(cancelled.call("run_tests", {}))
    assert called(tool).text.startswith("Tests: fail.")


def test_a_planted_byte_cache_is_not_what_the_tests_run(place: Place) -> None:
    # A cache made from the fixed module, left beside a module back to the
    # bug with the fixed one's size and time, is what Python would load in
    # the folder itself.
    fixed = place.work / "pager.py"
    fixed.write_text(FIXED)
    cache = place.work / "__pycache__" / f"pager.{sys.implementation.cache_tag}.pyc"
    py_compile.compile(str(fixed), cfile=str(cache))
    times = fixed.stat()
    fixed.write_text(PAGER.replace("size\n", "size    \n"))
    os.utime(fixed, ns=(times.st_atime_ns, times.st_mtime_ns))
    assert fixed.stat().st_size == times.st_size
    assert called(place.tool()).text.startswith("Tests: fail.")


def test_tests_past_their_time_give_unknown(place: Place) -> None:
    (place.work / "pager.py").write_text("import time\ntime.sleep(30)\n" + FIXED)
    said = called(place.tool(dataclasses.replace(RULES, seconds=1)))
    assert said.text.startswith("Tests: unknown."), said.text
    assert "The tests timed out after 1 seconds." in said.text


def test_an_argument_is_a_mistake_the_model_can_fix(place: Place) -> None:
    said = called(place.tool(), {"path": "tests"})
    assert (said.text, said.is_error) == ("run_tests takes no arguments.", True)


class ChangingExecutor:
    """Runs each step directly as root, and changes the folder right before its copy."""

    def __init__(self, place: Place) -> None:
        self._place = place
        self._inner = DirectExecutor(Path("/"), SystemClock())

    async def run(self, command: Command) -> ExecResult | Failure:
        if any("copytree" in part for part in command.argv):
            (self._place.work / "pager.py").write_text(FIXED)
        return await self._inner.run(command)

    def wall(self) -> JsonObject:
        return self._inner.wall()

    def kill_all(self) -> None:
        self._inner.kill_all()


def test_a_folder_that_changes_while_it_is_copied_is_not_tested(place: Place) -> None:
    said = called(place.tool(root=ChangingExecutor(place)))
    assert said.text.startswith("Tests: unknown."), said.text
    assert "changed while it was copied" in said.text
    assert list(place.runs.iterdir()) == []


def test_the_tool_is_listed_as_run_tests_and_changes_nothing(place: Place) -> None:
    tool = place.tool()
    assert [entry.spec.name for entry in tool.list_tools()] == ["run_tests"]
    assert tool.list_tools()[0].action_class == "read"
    planned = asyncio.run(tool.plan("run_tests", {}))
    assert isinstance(planned, Failure)

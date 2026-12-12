"""The wall test runner's own steps: its folders, walls, sync, recorder and clearing."""

import asyncio
import dataclasses
import json
import os
import shutil
import stat
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from lamplighter.adapters import CountingIds, FakeWallProcesses, SystemClock
from lamplighter.adapters.in_memory import InMemoryWorkspace
from lamplighter.adapters.test_runner import WallTestRunner
from lamplighter.adapters.test_runner import runner as runner_module
from lamplighter.ports import (
    Command,
    CopyWall,
    ExecResult,
    Failure,
    FrozenPath,
    JsonObject,
    LinesSeen,
    TestJob,
    TestReport,
    TestRules,
)
from tests.contract.made_up_git import GIT
from tests.direct_executor import DirectExecutor
from tests.workspace_kit import (
    CODE_RULES,
    NOW,
    REPOS,
    SHOP_MAIN,
    code_request,
    made,
    run,
    saved,
)

PYTHON = sys.executable


@dataclass
class Walls:
    """Makes walls that run commands as they are, and notes each wall and command."""

    made: list[tuple[CopyWall, bool]] = field(default_factory=lambda: [])
    commands: list[Command] = field(default_factory=lambda: [])

    def __call__(self, wall: CopyWall, loopback: bool) -> "NotedExecutor":
        self.made.append((wall, loopback))
        return NotedExecutor(DirectExecutor(Path(wall.work), SystemClock()), self)


@dataclass
class NotedExecutor:
    inner: DirectExecutor
    walls: Walls

    async def run(self, command: Command) -> ExecResult | Failure:
        self.walls.commands.append(command)
        return await self.inner.run(command)

    def wall(self) -> JsonObject:
        return self.inner.wall()

    def kill_all(self) -> None:
        self.inner.kill_all()


@dataclass
class Bench:
    """A copy of the made-up shop with a saved change, and a runner over it."""

    root: Path
    workspace: InMemoryWorkspace
    walls: Walls
    processes: FakeWallProcesses
    commit: str
    uv: str = "/made/up/uv"
    git: str = GIT

    def runner(self) -> WallTestRunner:
        return WallTestRunner(
            str(self.root),
            str(self.scratches),
            self.workspace,
            self.walls,
            self.processes,
            self.uv,
            self.git,
            "/usr/bin:/bin",
            CountingIds("run"),
            SystemClock(),
        )

    def run(self, rules: TestRules, changed: tuple[str, ...] = ()) -> TestReport:
        job = TestJob("w1", self.commit, rules, changed)
        return run(self.runner().run(job))

    @property
    def place(self) -> Path:
        return self.root / "checks" / "run-0001"

    @property
    def scratches(self) -> Path:
        return self.root.parent / "scratches"

    @property
    def scratch(self) -> Path:
        return self.scratches / "lamplighter-tests-run-0001"

    @property
    def marker(self) -> str:
        return str(self.root / "walls" / "run-0001")


def bench(tmp_path: Path, edits: dict[str, str] | None = None) -> Bench:
    workspace = InMemoryWorkspace(tmp_path / "copies", REPOS, {"shop": CODE_RULES})
    handle = made(run(workspace.create("w1", code_request(), NOW)))
    for path, text in (edits or {}).items():
        Path(handle.folder, path).write_text(text)
    commit = saved(run(workspace.diff("w1", NOW))).commit
    assert commit is not None
    (tmp_path / "scratches").mkdir()
    return Bench(tmp_path / "code", workspace, Walls(), FakeWallProcesses(), commit)


def rules(code: str, **changes: object) -> TestRules:
    made_rules = dataclasses.replace(
        CODE_RULES, command=(PYTHON, "-c", code), record=()
    )
    return dataclasses.replace(made_rules, **changes)  # type: ignore[arg-type]


class NotedEnds(FakeWallProcesses):
    """Notes each end, and makes each after the first `slow_after` take a while."""

    def __init__(self, slow_after: int | None = None) -> None:
        super().__init__()
        self.ends: list[str] = []
        self._slow_after = slow_after

    async def end(self, marker: str) -> None | Failure:
        self.ends.append(marker)
        if self._slow_after is not None and len(self.ends) > self._slow_after:
            await asyncio.sleep(0.3)
        return await super().end(marker)


def test_the_tests_run_in_the_export_with_protected_files_as_the_base(
    tmp_path: Path,
) -> None:
    edits = {
        "shop/prices.py": "def total(items):\n    return 0\n",
        "tests/test_prices.py": "made up by the agent\n",
    }
    shop = bench(tmp_path, edits)
    show = (
        "print(open('shop/prices.py').read())\n"
        "print(open('tests/test_prices.py').read())"
    )
    report = shop.run(rules(show))
    assert report.ended == "exited", report.output_tail
    assert "return 0" in report.output_tail
    assert "assert total([1, 2]) == 3" in report.output_tail
    assert "made up by the agent" not in report.output_tail


def test_the_tests_run_behind_a_wall_that_freezes_the_recorder_and_venv(
    tmp_path: Path,
) -> None:
    shop = bench(tmp_path)
    shop.run(rules("pass", loopback=True))
    scratch = shop.scratch
    (_, tests_wall) = shop.walls.made
    assert tests_wall == (
        CopyWall(
            str(shop.place / "tree"),
            str(scratch),
            (
                FrozenPath("folder", str(scratch / "recorder")),
                FrozenPath("folder", str(scratch / "venv")),
            ),
            shop.marker,
        ),
        True,
    )
    _, command = shop.walls.commands
    assert (command.cwd, command.profile) == (
        str(shop.place / "tree"),
        "workspace_write",
    )
    assert command.wall_ms == CODE_RULES.seconds * 1000


def test_the_tests_get_the_run_s_own_variables_and_none_of_yours(
    tmp_path: Path,
) -> None:
    shop = bench(tmp_path)
    shop.run(rules("pass"))
    scratch = shop.scratch
    _, command = shop.walls.commands
    assert dict(command.env) == {
        "PATH": f"{scratch}/venv/bin:/usr/bin:/bin",
        "HOME": str(scratch / "home"),
        "TMPDIR": str(scratch / "tmp"),
        "TMPPREFIX": str(scratch / "tmp" / "zsh"),
        "LANG": "en_US.UTF-8",
        "TERM": "dumb",
        "NO_COLOR": "1",
        "UV_PROJECT_ENVIRONMENT": str(scratch / "venv"),
        "UV_OFFLINE": "1",
        "UV_NO_CACHE": "1",
        "UV_PYTHON_DOWNLOADS": "never",
    }


def git_answer(*args: str) -> str:
    """Give code that prints what the run's git answers to `args`, in the export."""
    # In bytes, so no line end of git's answer is turned.
    ran = f"subprocess.run({[GIT, *args]!r}, capture_output=True, check=True)"
    return f"import subprocess; print({ran}.stdout.decode(), end='')"


# Prints every file of the export, git's own folder left out.
EXPORT_FILES = (
    "import os\n"
    "for top, folders, names in os.walk('.'):\n"
    "    folders[:] = [name for name in folders if name != '.git']\n"
    "    print('\\n'.join(os.path.relpath(os.path.join(top, n)) for n in names))\n"
)


def test_the_tests_run_in_a_repository_of_one_commit_of_the_export(
    tmp_path: Path,
) -> None:
    shop = bench(tmp_path)
    listed = shop.run(rules(git_answer("ls-files"))).output_tail.split()
    shop = bench(tmp_path / "again")
    files = shop.run(rules(EXPORT_FILES)).output_tail.split()
    assert listed and listed == sorted(files)
    shop = bench(tmp_path / "log")
    log = shop.run(rules(git_answer("log", "--format=%an <%ae> %s"))).output_tail
    assert log == "Lamplighter <lamplighter@localhost.invalid> snapshot\n"


def test_the_commit_holds_protected_files_as_the_base_has_them(
    tmp_path: Path,
) -> None:
    shop = bench(tmp_path, {"tests/test_prices.py": "made up by the agent\n"})
    show = git_answer("show", "HEAD:tests/test_prices.py")
    report = shop.run(rules(show))
    assert (report.ended, report.exit_code) == ("exited", 0), report.output_tail
    assert report.output_tail == SHOP_MAIN["tests/test_prices.py"].decode()


def test_the_commit_holds_ignored_files_and_reads_no_attribute(
    tmp_path: Path,
) -> None:
    edits = {
        ".gitignore": "shop/prices.py\n",
        ".gitattributes": "*.py text eol=lf\n",
        "shop/prices.py": "def total(items):\r\n    return 0\r\n",
    }
    shop = bench(tmp_path, edits)
    show = git_answer("cat-file", "-p", "HEAD:shop/prices.py")
    report = shop.run(rules(show))
    # Kept, though ignored, and as written: no attribute turned its ends.
    assert report.output_tail == "def total(items):\r\n    return 0\r\n"


def test_the_repository_is_made_in_a_wall_of_its_own_before_the_tests(
    tmp_path: Path,
) -> None:
    shop = bench(tmp_path)
    shop.run(rules("pass", loopback=True))
    scratch = shop.scratch
    (repository_wall, _) = shop.walls.made
    recorder = FrozenPath("folder", str(scratch / "recorder"))
    # No loopback, though the tests may use it: git reaches no network.
    assert repository_wall == (
        CopyWall(str(shop.place / "tree"), str(scratch), (recorder,), shop.marker),
        False,
    )
    repository, _ = shop.walls.commands
    assert repository.argv[:2] == ("/bin/bash", "-c")
    assert repository.cwd == str(shop.place / "tree")
    # No setting of yours is read: not git's, and not your home's.
    assert {
        name: repository.env[name]
        for name in ("GIT", "GIT_CONFIG_NOSYSTEM", "GIT_CONFIG_GLOBAL", "HOME")
    } == {
        "GIT": GIT,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "HOME": str(scratch / "home"),
    }


def test_a_repository_that_cannot_be_made_could_not_run(tmp_path: Path) -> None:
    shop = bench(tmp_path)
    shop.git = str(tmp_path / "made-up-git")
    report = shop.run(rules("print('the tests ran')"))
    assert report.ended == "could_not_run"
    assert report.output_tail.startswith(
        "The export could not be made a git repository.\n"
    )
    assert "made-up-git" in report.output_tail
    assert len(shop.walls.commands) == 1
    assert not shop.place.exists()


def test_the_recorder_watches_only_changed_python_files_under_record(
    tmp_path: Path,
) -> None:
    shop = bench(tmp_path)
    show = "import os; print(open(os.environ['LAMPLIGHTER_RECORD_LIST']).read())"
    changed = ("SHOP/prices.py", "tests/test_prices.py", "shop/new\nline.py")
    report = shop.run(rules(show, record=("shop",)), changed)
    assert report.output_tail == "SHOP/prices.py\n\n"
    scratch = shop.scratch
    _, command = shop.walls.commands
    assert {name: command.env[name] for name in command.env if "RECORD" in name} == {
        "LAMPLIGHTER_RECORD_ROOT": str(shop.place / "tree"),
        "LAMPLIGHTER_RECORD_OUT": str(scratch / "recorder-out"),
        "LAMPLIGHTER_RECORD_LIST": str(scratch / "recorder" / "files"),
    }
    assert command.env["PYTHONPATH"] == str(scratch / "recorder")


def test_the_lines_the_tests_ran_are_read_from_the_recorder(tmp_path: Path) -> None:
    shop = bench(tmp_path)
    call = "from shop.prices import total; total([1])"
    report = shop.run(rules(call, record=("shop",)), ("shop/prices.py",))
    assert report.seen == (LinesSeen("shop/prices.py", (2,), (2,)),)


def test_with_no_changed_file_to_watch_the_recorder_is_off(tmp_path: Path) -> None:
    shop = bench(tmp_path)
    report = shop.run(rules("import sys; print(sys.path)", record=("shop",)))
    assert report.seen is None
    _, command = shop.walls.commands
    assert "PYTHONPATH" not in command.env


def write_uv(path: Path, code: int) -> str:
    """Write a made-up uv that shows what it was given, then exits with `code`."""
    path.write_text(
        f"#!{PYTHON}\nimport os, sys\n"
        "print(sys.argv[1:], os.getcwd())\n"
        "print(sorted(os.listdir(os.environ['UV_CACHE_DIR'])))\n"
        f"sys.exit({code})\n"
    )
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


def uv_bench(tmp_path: Path, code: int) -> Bench:
    shop = bench(tmp_path)
    cache = shop.root / "cache" / "shop"
    cache.mkdir(parents=True)
    (cache / "made-up.whl").write_text("a wheel")
    shop.uv = write_uv(tmp_path / "uv", code)
    return shop


def test_a_uv_repository_syncs_its_venv_from_a_clone_of_the_cache(
    tmp_path: Path,
) -> None:
    shop = uv_bench(tmp_path, 0)
    report = shop.run(rules("print('the tests ran')", env="uv"))
    assert report.output_tail == "the tests ran\n"
    _, sync, test = shop.walls.commands
    scratch = shop.scratch
    assert sync.argv == (shop.uv, "sync", "--frozen", "--offline")
    assert sync.cwd == str(shop.place / "tree")
    assert sync.env["UV_CACHE_DIR"] == str(scratch / "uv-cache")
    assert "UV_NO_CACHE" not in sync.env
    # The sync's wall may write the venv; the tests' wall may not.
    _, (sync_wall, _), (test_wall, _) = shop.walls.made
    assert sync_wall.frozen == (FrozenPath("folder", str(scratch / "recorder")),)
    assert FrozenPath("folder", str(scratch / "venv")) in test_wall.frozen
    assert test.argv[0] == PYTHON


def test_a_sync_that_fails_could_not_run_and_says_what_uv_said(
    tmp_path: Path,
) -> None:
    shop = uv_bench(tmp_path, 2)
    report = shop.run(rules("print('the tests ran')", env="uv"))
    assert report.ended == "could_not_run"
    assert report.output_tail.startswith("The sync of the tests' venv failed.\n")
    assert "['made-up.whl']" in report.output_tail
    assert len(shop.walls.commands) == 2
    assert not shop.place.exists()


def test_a_missing_cache_could_not_run(tmp_path: Path) -> None:
    shop = bench(tmp_path)
    report = shop.run(rules("pass", env="uv"))
    assert report.ended == "could_not_run"
    assert report.output_tail.startswith("The uv cache ")
    # Only the repository was made; no sync and no tests ran.
    assert len(shop.walls.commands) == 1


def test_a_cache_that_cannot_be_copied_could_not_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shop = uv_bench(tmp_path, 0)

    async def failed(cache: str, into: str, source: str) -> Failure:
        return Failure("unavailable", "none", "The made-up copy failed.", source)

    monkeypatch.setattr(runner_module, "clone", failed)
    report = shop.run(rules("pass", env="uv"))
    assert (report.ended, report.output_tail) == (
        "could_not_run",
        "The made-up copy failed.",
    )
    assert len(shop.walls.commands) == 1


def test_the_run_s_folder_and_wall_files_are_removed(tmp_path: Path) -> None:
    shop = bench(tmp_path)
    walls = shop.root / "walls"
    profile = f"open('{walls}/run-0001.x.sb', 'w')"
    report = shop.run(rules(profile))
    assert report.ended == "exited", report.output_tail
    assert list((shop.root / "checks").iterdir()) == []
    assert list((shop.root / "walls").iterdir()) == []
    assert list(shop.scratches.iterdir()) == []


def test_the_scratch_is_made_for_you_alone_in_the_scratches_folder(
    tmp_path: Path,
) -> None:
    shop = bench(tmp_path)
    show = (
        "import os\n"
        "scratch = os.path.dirname(os.environ['TMPDIR'])\n"
        "print(scratch, oct(os.stat(scratch).st_mode & 0o777))\n"
    )
    report = shop.run(rules(show))
    assert report.output_tail == f"{shop.scratch} 0o700\n"


def test_a_link_at_the_scratch_s_name_stops_the_run_and_is_left(
    tmp_path: Path,
) -> None:
    # Another user may make a link where a run's scratch will be. Neither
    # the run nor its clearing follows it.
    shop = bench(tmp_path)
    yours = tmp_path / "yours"
    yours.mkdir()
    (yours / "notes.txt").write_text("made up\n")
    shop.scratch.symlink_to(yours)
    report = shop.run(rules("print('the tests ran')"))
    assert report.ended == "could_not_run"
    assert report.output_tail == (
        f"The tests' scratch {shop.scratch} is not a folder of yours, so it was left."
    )
    assert shop.walls.commands == []
    assert shop.scratch.is_symlink()
    assert sorted(p.name for p in yours.iterdir()) == ["notes.txt"]


def test_processes_left_running_keep_the_folder_and_say_so(tmp_path: Path) -> None:
    shop = bench(tmp_path)
    shop.processes.start(shop.marker)
    shop.processes.undying.add(shop.marker)
    report = shop.run(rules("print('the tests ran')"))
    assert report.ended == "could_not_run"
    assert report.output_tail.startswith(
        "Processes the tests started could not be ended: "
    )
    assert report.seen is None
    assert shop.place.exists()
    assert shop.scratch.exists()


def test_the_scratch_is_removed_before_the_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # So a kill between the two leaves the folder, by which a start finds
    # the run, and never a scratch alone.
    shop = bench(tmp_path)
    remove = runner_module.remove_tree

    def keep_the_folder(path: str) -> bool:
        return False if path == str(shop.place) else remove(path)

    monkeypatch.setattr(runner_module, "remove_tree", keep_the_folder)
    report = shop.run(rules("print('the tests ran')"))
    assert report.output_tail == f"The tests' folder {shop.place} could not be removed."
    assert not shop.scratch.exists()
    assert shop.place.exists()


def test_the_processes_are_ended_after_the_tests_and_again_at_the_clearing(
    tmp_path: Path,
) -> None:
    shop = bench(tmp_path)
    shop.processes = NotedEnds()
    shop.run(rules("pass"))
    assert shop.processes.ends == [shop.marker, shop.marker]


def cancel_once(
    runner: WallTestRunner, job: TestJob, ready: Callable[[], bool]
) -> TestReport:
    """Start the run, cancel it once `ready` holds, and give its report."""

    async def cancelled() -> TestReport:
        task = asyncio.ensure_future(runner.run(job))
        # A run that ends before `ready` holds gives its report, so the
        # test fails on it rather than waiting for ever.
        while not ready() and not task.done():
            await asyncio.sleep(0.01)
        task.cancel()
        return await task

    return run(cancelled())


def test_a_cancel_while_the_run_is_cleared_still_clears_it_and_stops(
    tmp_path: Path,
) -> None:
    shop = bench(tmp_path)
    processes = shop.processes = NotedEnds(slow_after=1)
    job = TestJob("w1", shop.commit, rules("pass"), ())
    report = cancel_once(shop.runner(), job, lambda: len(processes.ends) == 2)
    assert report.ended == "stopped"
    assert not shop.place.exists()


def test_a_cancel_while_the_repository_is_made_stops_and_clears(
    tmp_path: Path,
) -> None:
    shop = bench(tmp_path)
    slow_git = tmp_path / "slow-git"
    slow_git.write_text("#!/bin/sh\nexec sleep 30\n")
    slow_git.chmod(stat.S_IRWXU)
    shop.git = str(slow_git)
    job = TestJob("w1", shop.commit, rules("print('the tests ran')"), ())
    report = cancel_once(shop.runner(), job, lambda: len(shop.walls.commands) == 1)
    assert report.ended == "stopped"
    assert len(shop.walls.commands) == 1
    assert not shop.place.exists()


def test_a_cancel_with_processes_left_stops_and_keeps_the_folder(
    tmp_path: Path,
) -> None:
    shop = bench(tmp_path)
    shop.processes.start(shop.marker)
    shop.processes.undying.add(shop.marker)
    job = TestJob("w1", shop.commit, rules("import time; time.sleep(30)"), ())
    report = cancel_once(shop.runner(), job, lambda: len(shop.walls.commands) == 2)
    # Stopped, as a cancel asked, though the left processes keep the folder.
    assert report.ended == "stopped"
    assert shop.place.exists()


def test_a_cancel_while_the_tests_processes_are_ended_stops_and_clears(
    tmp_path: Path,
) -> None:
    shop = bench(tmp_path)
    processes = shop.processes = NotedEnds(slow_after=0)
    job = TestJob("w1", shop.commit, rules("pass"), ())
    report = cancel_once(shop.runner(), job, lambda: len(processes.ends) == 1)
    assert report.ended == "stopped"
    assert processes.ends == [shop.marker, shop.marker]
    assert not shop.place.exists()


def test_a_cache_lock_that_cannot_be_taken_could_not_run(tmp_path: Path) -> None:
    shop = uv_bench(tmp_path, 0)
    # The lock is opened without following a link, so a link refuses it.
    (shop.root / "cache" / "shop.lock").symlink_to(tmp_path / "elsewhere")
    report = shop.run(rules("pass", env="uv"))
    assert report.ended == "could_not_run"
    assert report.output_tail.startswith("The uv cache's lock could not be taken: ")
    assert len(shop.walls.commands) == 1
    assert not shop.place.exists()


def test_a_wall_file_that_cannot_be_removed_could_not_run(tmp_path: Path) -> None:
    shop = bench(tmp_path)
    # A folder where a wall's profile would be, which unlinking refuses.
    (shop.root / "walls" / "run-0001.profile" / "inside").mkdir(parents=True)
    report = shop.run(rules("print('the tests ran')"))
    assert report.ended == "could_not_run"
    assert report.output_tail.startswith(
        f"The wall's file {shop.root / 'walls' / 'run-0001.profile'} could not be"
    )
    # The folder is kept, so the clearing at the next start finds the run.
    assert shop.place.exists()


def test_a_folder_already_there_could_not_run(tmp_path: Path) -> None:
    shop = bench(tmp_path)
    (shop.place / "tree").mkdir(parents=True)
    report = shop.run(rules("print('the tests ran')"))
    assert report.ended == "could_not_run"
    assert report.output_tail.startswith("The tests' folders could not be made: ")
    assert shop.walls.commands == []


def test_a_record_the_tests_forged_changes_only_the_lines_seen(
    tmp_path: Path,
) -> None:
    shop = bench(tmp_path)
    forged = {"shop/prices.py": {"lines": [2], "ran": [2]}}
    write = (
        "import json, os\n"
        "out = os.environ['LAMPLIGHTER_RECORD_OUT']\n"
        f"open(out + '/lines-1-0.json', 'w').write({json.dumps(json.dumps(forged))})\n"
        "raise SystemExit(1)\n"
    )
    report = shop.run(rules(write, record=("shop",)), ("shop/prices.py",))
    assert (report.ended, report.exit_code) == ("exited", 1)
    assert report.seen == (LinesSeen("shop/prices.py", (2,), (2,)),)


def left_run(shop: Bench, name: str) -> Path:
    """Make the folder, scratch and marker of a run a kill of the service cut off."""
    folder = shop.root / "checks" / name
    (folder / "tree").mkdir(parents=True)
    (folder / "tree" / "half.txt").write_text("an export cut off\n")
    scratch = shop.scratches / f"lamplighter-tests-{name}"
    (scratch / "tmp").mkdir(parents=True)
    (scratch / "tmp" / "half.txt").write_text("a test cut off\n")
    (shop.root / "walls").mkdir(exist_ok=True)
    (shop.root / "walls" / name).touch()
    (shop.root / "walls" / f"{name}.made-up.sb").write_text("(version 1)\n")
    return folder


def test_runs_a_stopped_service_left_are_cleared(tmp_path: Path) -> None:
    shop = bench(tmp_path)
    shop.processes = NotedEnds()
    first, second = left_run(shop, "left-1"), left_run(shop, "left-2")
    assert run(shop.runner().clear_left()) == ()
    assert not first.exists() and not second.exists()
    assert list(shop.scratches.iterdir()) == []
    assert list((shop.root / "walls").iterdir()) == []
    walls = shop.root / "walls"
    assert shop.processes.ends == [str(walls / "left-1"), str(walls / "left-2")]


def test_a_left_run_whose_processes_live_on_keeps_its_folder(tmp_path: Path) -> None:
    shop = bench(tmp_path)
    folder = left_run(shop, "left-1")
    marker = str(shop.root / "walls" / "left-1")
    shop.processes.start(marker)
    shop.processes.undying.add(marker)
    (problem,) = run(shop.runner().clear_left())
    assert problem.startswith("Processes the tests started could not be ended: ")
    assert folder.exists()


def test_a_left_run_whose_wall_files_went_first_is_cleared(tmp_path: Path) -> None:
    # A kill between the removal of the wall files and that of the scratch.
    shop = bench(tmp_path)
    folder = left_run(shop, "left-1")
    for path in (shop.root / "walls").iterdir():
        path.unlink()
    assert run(shop.runner().clear_left()) == ()
    assert not folder.exists()
    assert list(shop.scratches.iterdir()) == []


def test_a_left_run_whose_scratch_went_too_is_cleared(tmp_path: Path) -> None:
    # A kill between the removal of the scratch and that of the folder.
    shop = bench(tmp_path)
    folder = left_run(shop, "left-1")
    for path in (shop.root / "walls").iterdir():
        path.unlink()
    shutil.rmtree(shop.scratches / "lamplighter-tests-left-1")
    assert run(shop.runner().clear_left()) == ()
    assert not folder.exists()


def test_a_left_scratch_that_is_not_yours_is_left_and_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shop = bench(tmp_path)
    folder = left_run(shop, "left-1")
    scratch = shop.scratches / "lamplighter-tests-left-1"
    someone_else = os.getuid() + 1
    monkeypatch.setattr(runner_module.os, "getuid", lambda: someone_else)
    (problem,) = run(shop.runner().clear_left())
    assert problem == (
        f"The tests' scratch {scratch} is not a folder of yours, so it was left."
    )
    assert (scratch / "tmp" / "half.txt").exists()
    # The folder stays too, so the next start tries the run again.
    assert folder.exists()


def test_with_no_run_ever_made_there_is_nothing_to_clear(tmp_path: Path) -> None:
    assert run(bench(tmp_path).runner().clear_left()) == ()

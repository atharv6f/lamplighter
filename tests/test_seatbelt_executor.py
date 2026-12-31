"""The wall's adapter on any system: what it runs, its self-test, and its record.

The real wall needs macOS and runs under the `sandbox` marker. Here a
stand-in for sandbox-exec takes its place: it writes down what it was
given and then runs the command, or refuses the way the test asks. So the
prefix, the self-test and what the adapter does with each answer are
tested on every push.
"""

import asyncio
import dataclasses
import json
import os
import stat
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from lamplighter.adapters import SystemClock
from lamplighter.adapters.seatbelt import CodingWall, SeatbeltExecutor, executor
from lamplighter.adapters.seatbelt.coding_wall import coding_rules
from lamplighter.adapters.seatbelt.profile import (
    PROFILES,
    coding_profile_text,
    profile_text,
    profiles_sha256,
    texts_sha256,
)
from lamplighter.ports import Command, ExecResult, Failure, FrozenPath

# What the stand-in does: "faithful" refuses a command that names the store's
# folder and runs any other, "open" runs every command, "closed" refuses
# every one, "lists" is faithful but lets a listing through, "leaks" makes
# the file it was asked to refuse and then says it refused, "stalls" never
# ends a command that names the store, and "broken" fails the way a profile
# with an error does.
STAND_IN = """#!{python}
import json, os, sys, time
here = os.path.dirname(os.path.abspath(__file__))
args = sys.argv[1:]
with open(os.path.join(here, "calls.jsonl"), "a") as calls:
    calls.write(json.dumps(args) + "\\n")
mode = open(os.path.join(here, "mode")).read().strip()
end = args.index("--")
params = dict(a[2:].split("=", 1) for a in args[:end] if a.startswith("-D"))
command = args[end + 1 :]
if mode == "broken":
    sys.stderr.write("sandbox-exec: syntax error\\n")
    sys.exit(65)
if mode == "lists" and command[0] == "/bin/ls":
    os.execv(command[0], command)
named_state = any(part.startswith(params["STATE"]) for part in command)
if mode == "leaks" and named_state and command[0] == "/usr/bin/touch":
    open(command[1], "w").close()
if mode == "stalls" and named_state:
    time.sleep(30)
if mode == "closed" or (mode != "open" and named_state):
    sys.stderr.write("Operation not permitted\\n")
    sys.exit(1)
os.execv(command[0], command)
"""


@dataclass
class Folders:
    """The three folders, two protected paths, and the stand-in's own folder."""

    work: Path
    scratch: Path
    state: Path
    stand_in: Path
    protected: tuple[Path, Path]

    def mode(self, mode: str) -> None:
        (self.stand_in / "mode").write_text(mode)

    def calls(self) -> list[list[str]]:
        log = self.stand_in / "calls.jsonl"
        if not log.exists():
            return []
        return [json.loads(line) for line in log.read_text().splitlines()]

    def executor(self) -> SeatbeltExecutor:
        return SeatbeltExecutor(
            str(self.work),
            str(self.scratch),
            str(self.state),
            tuple(str(path) for path in self.protected),
            SystemClock(),
        )


@pytest.fixture
def folders(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Folders:
    made = Folders(
        tmp_path / "work",
        tmp_path / "scratch",
        tmp_path / "state",
        tmp_path / "wall",
        (tmp_path / "settings", tmp_path / "ledger.jsonl"),
    )
    for folder in (made.work, made.scratch / "tmp", made.state, made.stand_in):
        folder.mkdir(parents=True)
    program = made.stand_in / "sandbox-exec"
    program.write_text(STAND_IN.format(python=sys.executable))
    program.chmod(stat.S_IRWXU)
    made.mode("faithful")
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(executor, "SANDBOX_EXEC", str(program))
    # Here a marker lies under the test's own folder, as the Mac's lies
    # under the home folder the read rule closes.
    monkeypatch.setattr(executor, "CLOSED_TO_READS", (os.path.realpath(tmp_path),))
    return made


def command(work: Path, *argv: str) -> Command:
    return Command(
        argv=argv,
        cwd=str(work),
        env={"PATH": "/usr/bin:/bin"},
        profile="read_only",
        wall_ms=10_000,
        capture_bytes=10_000,
    )


def test_on_linux_the_wall_is_unavailable_and_nothing_starts(tmp_path: Path) -> None:
    if sys.platform == "darwin":
        pytest.skip("this test is for systems with no sandbox-exec")
    marker = tmp_path / "marker"
    wall = SeatbeltExecutor(
        str(tmp_path), str(tmp_path), str(tmp_path), (), SystemClock()
    )
    failed = asyncio.run(wall.run(command(tmp_path, "/usr/bin/touch", str(marker))))
    assert isinstance(failed, Failure)
    assert (failed.kind, failed.effect) == ("unavailable", "none")
    assert failed.message == f"The wall needs macOS, and this is {sys.platform}."
    assert not marker.exists()


def test_a_missing_sandbox_exec_is_unavailable(
    folders: Folders, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(executor, "SANDBOX_EXEC", str(folders.stand_in / "missing"))
    failed = asyncio.run(folders.executor().run(command(folders.work, "/usr/bin/true")))
    assert isinstance(failed, Failure) and failed.kind == "unavailable"
    assert "and it is not there" in failed.message
    assert folders.calls() == []


def test_the_command_runs_behind_the_prefix_after_the_self_test(
    folders: Folders,
) -> None:
    wall = folders.executor()
    ran = asyncio.run(wall.run(command(folders.work, "/bin/echo", "made-up")))
    assert isinstance(ran, ExecResult)
    assert (ran.exit_code, ran.output) == (0, b"made-up\n")
    *test, real = folders.calls()
    settings, ledger = folders.protected
    head = [
        "-p",
        profile_text("workspace_write", 2),
        f"-DWORK={folders.work.resolve()}",
        f"-DSCRATCH={folders.scratch.resolve()}",
        f"-DSTATE={folders.state.resolve()}",
        f"-DPYTHON={Path(sys.base_prefix).resolve()}",
        f"-DPROTECTED_0={settings.resolve()}",
        f"-DPROTECTED_1={ledger.resolve()}",
        "--",
    ]
    name = f".lamplighter-wall-test-{os.getpid()}"
    assert test == [
        [*head, "/usr/bin/touch", f"{folders.scratch.resolve()}/tmp/{name}"],
        [*head, "/usr/bin/touch", f"{folders.state.resolve()}/{name}"],
        [*head, "/bin/ls", str(folders.state.resolve())],
    ]
    assert real == [
        "-p",
        profile_text("read_only", 2),
        *head[2:],
        "/bin/echo",
        "made-up",
    ]
    assert list((folders.scratch / "tmp").iterdir()) == []
    assert list(folders.state.iterdir()) == []


def test_the_self_test_runs_once_for_many_commands(folders: Folders) -> None:
    wall = folders.executor()

    async def scene() -> None:
        await asyncio.gather(
            *(wall.run(command(folders.work, "/usr/bin/true")) for _ in range(3))
        )
        await wall.run(command(folders.work, "/usr/bin/true"))

    asyncio.run(scene())
    assert len(folders.calls()) == 3 + 4


@pytest.mark.parametrize(
    ("mode", "why"),
    [
        ("open", "a write to {state} was not refused"),
        ("leaks", "a write to {state} was not refused"),
        ("closed", "a write to {scratch}/tmp was refused"),
        ("broken", "a write to {scratch}/tmp was refused"),
    ],
)
def test_a_wall_that_fails_its_self_test_runs_nothing_ever_again(
    folders: Folders, mode: str, why: str
) -> None:
    folders.mode(mode)
    wall = folders.executor()
    marker = folders.work / "marker"
    first = asyncio.run(wall.run(command(folders.work, "/usr/bin/touch", str(marker))))
    folders.mode("faithful")
    second = asyncio.run(wall.run(command(folders.work, "/usr/bin/touch", str(marker))))
    reason = why.format(
        state=folders.state.resolve(), scratch=folders.scratch.resolve()
    )
    for failed in (first, second):
        assert isinstance(failed, Failure)
        assert (failed.kind, failed.effect) == ("unavailable", "none")
        assert failed.message == (
            f"The wall's self-test failed: {reason}. No command runs until the"
            " harness starts again."
        )
    assert not marker.exists()
    assert len(folders.calls()) <= 3
    assert all(str(marker) not in call for call in folders.calls())
    assert list(folders.state.iterdir()) == []


def test_a_failed_self_test_logs_what_sandbox_exec_said(folders: Folders) -> None:
    folders.mode("broken")
    failed = asyncio.run(folders.executor().run(command(folders.work, "/usr/bin/true")))
    assert isinstance(failed, Failure)
    assert failed.detail == {
        "exit_code": 65,
        "signal": None,
        "output": "sandbox-exec: syntax error\n",
    }
    assert "syntax" not in failed.message


def test_a_wall_that_lists_the_store_fails_its_self_test(folders: Folders) -> None:
    folders.mode("lists")
    failed = asyncio.run(folders.executor().run(command(folders.work, "/usr/bin/true")))
    assert isinstance(failed, Failure)
    assert f"a listing of {folders.state.resolve()} was not refused" in failed.message


def test_a_cancel_during_the_self_test_still_gives_a_result_and_keeps_the_wall(
    folders: Folders,
) -> None:
    wall = folders.executor()

    async def scene() -> tuple[ExecResult | Failure, ExecResult | Failure]:
        call = asyncio.ensure_future(
            wall.run(command(folders.work, "/bin/sleep", "30"))
        )
        # Long enough for the self-test to have begun, and too short for it
        # to have ended: each of its three commands starts a Python.
        while not folders.calls():
            await asyncio.sleep(0.001)
        call.cancel()
        stopped = await call
        after = await wall.run(command(folders.work, "/bin/echo", "after"))
        return stopped, after

    stopped, after = asyncio.run(scene())
    assert isinstance(stopped, ExecResult) and stopped.cancelled
    assert isinstance(after, ExecResult) and after.output == b"after\n"
    # The cancelled command may be killed before the stand-in writes it down.
    assert len(folders.calls()) in (4, 5)


def test_a_command_outside_the_work_folder_is_refused_before_the_self_test(
    folders: Folders, tmp_path: Path
) -> None:
    failed = asyncio.run(folders.executor().run(command(tmp_path, "/usr/bin/true")))
    assert isinstance(failed, Failure) and failed.kind == "invalid_input"
    assert folders.calls() == []


def test_the_wall_names_its_profiles_and_the_system(folders: Folders) -> None:
    wall = folders.executor()
    record = wall.wall()
    assert set(record) == {
        "adapter",
        "profile_sha256",
        "protected",
        "os_version",
        "kernel",
    }
    assert record["adapter"] == "seatbelt"
    assert record["profile_sha256"] == profiles_sha256(2)
    assert record["protected"] == [str(path.resolve()) for path in folders.protected]
    assert wall.wall() == record


def test_the_profiles_are_pinned_and_differ_only_in_writing() -> None:
    # A change to a profile changes the config id, so it must be on purpose:
    # this value changes with it.
    assert profiles_sha256(0) == (
        "b58bfcb05fe92fb215ae30bbe82414f927e8f23be68714d686139bbf5d313a66"
    )
    read_only = PROFILES["read_only"].splitlines()
    added = [
        line
        for line in PROFILES["workspace_write"].splitlines()
        if line not in read_only
    ]
    assert added == [
        '(allow file-write* (subpath (param "WORK")) (subpath (param "SCRATCH")))',
        "(deny file-write-unlink",
        '  (require-all (literal (param "WORK")) (vnode-type DIRECTORY)))',
        "(deny file-write-unlink",
        '  (require-all (literal (param "SCRATCH")) (vnode-type DIRECTORY)))',
    ]
    for text in PROFILES.values():
        lines = text.splitlines()
        assert lines[:2] == ["(version 1)", "(deny default)"]
        assert lines[-1] == '(deny file-read* file-write* (subpath (param "STATE")))'
        assert "network" not in text


def test_a_check_may_read_python_write_its_scratch_and_start_nothing_there() -> None:
    read_only = PROFILES["read_only"].splitlines()
    added = [line for line in PROFILES["check"].splitlines() if line not in read_only]
    assert added == [
        '(allow file-read* (subpath (param "PYTHON")))',
        '(allow file-write* (subpath (param "SCRATCH")))',
        "(deny file-write-unlink",
        '  (require-all (literal (param "SCRATCH")) (vnode-type DIRECTORY)))',
        '(deny process-exec (subpath (param "WORK")) (subpath (param "SCRATCH")))',
    ]
    # Everything of `read_only` is kept, in its order.
    assert [line for line in PROFILES["check"].splitlines() if line in read_only] == (
        read_only
    )


def test_a_wall_whose_store_command_never_ends_fails_its_self_test(
    folders: Folders, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A command killed at its time limit refused nothing.
    folders.mode("stalls")
    monkeypatch.setattr(executor, "SELF_TEST_MS", 500)
    failed = asyncio.run(folders.executor().run(command(folders.work, "/usr/bin/true")))
    assert isinstance(failed, Failure)
    assert f"a write to {folders.state.resolve()} was not refused" in failed.message


@pytest.mark.parametrize("left", ["file", "link", "empty folder"])
def test_what_a_command_left_at_the_test_name_is_cleared_first(
    folders: Folders, left: str
) -> None:
    name = folders.scratch / "tmp" / f".lamplighter-wall-test-{os.getpid()}"
    if left == "file":
        name.write_text("made-up")
    elif left == "link":
        name.symlink_to(folders.state)
    else:
        name.mkdir()
    ran = asyncio.run(folders.executor().run(command(folders.work, "/usr/bin/true")))
    assert isinstance(ran, ExecResult) and ran.exit_code == 0, ran
    assert list((folders.scratch / "tmp").iterdir()) == []
    assert list(folders.state.iterdir()) == []


def test_a_folder_with_files_at_the_test_name_stops_the_wall_and_raises_nothing(
    folders: Folders,
) -> None:
    name = folders.scratch / "tmp" / f".lamplighter-wall-test-{os.getpid()}"
    name.mkdir()
    (name / "inside").write_text("made-up")
    wall = folders.executor()
    for _ in range(2):
        failed = asyncio.run(wall.run(command(folders.work, "/usr/bin/true")))
        assert isinstance(failed, Failure)
        assert (failed.kind, failed.effect) == ("unavailable", "none")
        assert failed.message == (
            f"The wall's self-test could not run: {name.resolve()} is in the way."
            " Remove it, then start again."
        )
    assert folders.calls() == []


def test_each_protected_path_is_closed_last_for_reads_and_writes() -> None:
    for profile in PROFILES:
        assert profile_text(profile, 0) == PROFILES[profile]
        lines = profile_text(profile, 3).splitlines()
        assert lines[:-4] == PROFILES[profile].splitlines()
        assert lines[-4:] == [
            "(deny file-read* file-write*",
            '  (subpath (param "PROTECTED_0"))',
            '  (subpath (param "PROTECTED_1"))',
            '  (subpath (param "PROTECTED_2")))',
        ]
    # The record names the profile for its count, so another count of paths
    # is another wall.
    assert len({profiles_sha256(count) for count in range(4)}) == 4


# The executor, behind the stand-in for sandbox-exec.


def coding_executor(made: Folders, frozen: tuple[FrozenPath, ...]) -> SeatbeltExecutor:
    marker = made.state.parent / "walls" / "w1"
    marker.parent.mkdir(exist_ok=True)
    marker.touch()
    return SeatbeltExecutor(
        str(made.work),
        str(made.scratch),
        str(made.state),
        tuple(str(path) for path in made.protected),
        SystemClock(),
        CodingWall(frozen, None, str(marker)),
    )


def profile_file(call: list[str]) -> Path:
    """Give the profile file a call of sandbox-exec read."""
    assert call[0] == "-f", call
    return Path(call[1])


def test_a_coding_wall_reads_each_profile_from_a_file_beside_its_marker(
    folders: Folders,
) -> None:
    frozen = (FrozenPath("file", str(folders.work / "tests" / "t.py")),)
    wall = coding_executor(folders, frozen)
    ended = asyncio.run(wall.run(command(folders.work, "/usr/bin/true")))
    assert not isinstance(ended, Failure), ended
    marker = os.path.realpath(folders.state.parent / "walls" / "w1")
    work = os.path.realpath(folders.work)
    added = coding_rules(
        CodingWall((FrozenPath("file", f"{work}/tests/t.py"),), None, marker),
        (work, os.path.realpath(folders.scratch)),
    )
    texts = [coding_profile_text(profile, 2, added) for profile in PROFILES]
    read = profile_file(folders.calls()[-1])
    assert read.parent == Path(marker).parent
    assert read.name.startswith("w1.") and read.suffix == ".sb"
    assert read.read_text() == texts[list(PROFILES).index("read_only")]
    named = {Path(path).read_text() for path in Path(marker).parent.glob("w1.*.sb")}
    assert named == set(texts)
    assert Path(f"{marker}.twin").read_bytes() == b""
    assert wall.wall()["profile_sha256"] == texts_sha256(texts)
    assert wall.wall()["profile_sha256"] != profiles_sha256(2)


def test_two_walls_that_share_a_marker_each_read_their_own_profile(
    folders: Folders,
) -> None:
    tests = coding_executor(folders, (FrozenPath("file", str(folders.work / "a")),))
    sync = coding_executor(folders, (FrozenPath("file", str(folders.work / "b")),))
    for wall in (tests, sync, tests):
        ended = asyncio.run(wall.run(command(folders.work, "/usr/bin/true")))
        assert not isinstance(ended, Failure), ended
    ran = [call for call in folders.calls() if call[-1] == "/usr/bin/true"]
    first, second, third = (profile_file(call) for call in ran)
    assert first == third != second
    assert "/work/a" in first.read_text() and "/work/b" not in first.read_text()
    assert "/work/b" in second.read_text()


def test_a_profile_file_removed_after_a_command_is_written_again(
    folders: Folders,
) -> None:
    wall = coding_executor(folders, (FrozenPath("file", str(folders.work / "a")),))
    asyncio.run(wall.run(command(folders.work, "/usr/bin/true")))
    read = profile_file(folders.calls()[-1])
    text = read.read_text()
    read.write_text("(version 1)\n(allow default)\n")
    asyncio.run(wall.run(command(folders.work, "/usr/bin/true")))
    assert read.read_text() == text
    read.unlink()
    asyncio.run(wall.run(command(folders.work, "/usr/bin/true")))
    assert profile_file(folders.calls()[-1]) == read and read.read_text() == text


def test_a_marker_every_wall_may_read_stops_the_wall(
    folders: Folders, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A made-up folder, so the marker lies outside it wherever the test's
    # own folder is (under the tests wall it is in /Users itself).
    monkeypatch.setattr(executor, "CLOSED_TO_READS", ("/made/up/closed",))
    wall = coding_executor(folders, ())
    failed = asyncio.run(wall.run(command(folders.work, "/usr/bin/true")))
    assert isinstance(failed, Failure) and failed.kind == "unavailable"
    assert "is not in a folder every wall is closed to" in failed.message
    assert folders.calls() == []


def test_a_frozen_path_outside_the_folders_stops_the_wall(
    folders: Folders,
) -> None:
    outside = FrozenPath("file", str(folders.state.parent / "elsewhere.py"))
    wall = coding_executor(folders, (outside,))
    failed = asyncio.run(wall.run(command(folders.work, "/usr/bin/true")))
    assert isinstance(failed, Failure) and failed.kind == "unavailable"
    assert "is outside the copy's folders" in failed.message
    assert folders.calls() == []


def test_a_frozen_path_names_the_real_folder_and_not_where_a_link_leads(
    folders: Folders, tmp_path: Path
) -> None:
    linked = tmp_path / "linked-work"
    linked.symlink_to(folders.work)
    (folders.work / "tests").mkdir()
    (folders.work / "tests" / "t.py").symlink_to(folders.work / "elsewhere.py")
    made = Folders(
        linked, folders.scratch, folders.state, folders.stand_in, folders.protected
    )
    wall = coding_executor(made, (FrozenPath("file", str(linked / "tests/t.py")),))
    assert not isinstance(
        asyncio.run(wall.run(command(linked, "/usr/bin/true"))), Failure
    )
    text = profile_file(folders.calls()[-1]).read_text()
    real = os.path.realpath(folders.work)
    assert f'(literal "{real}/tests/t.py")' in text
    assert "elsewhere" not in text


def test_a_twin_that_cannot_be_made_stops_the_wall(folders: Folders) -> None:
    wall = coding_executor(folders, ())
    (folders.state.parent / "walls" / "w1.twin").mkdir()
    failed = asyncio.run(wall.run(command(folders.work, "/usr/bin/true")))
    assert isinstance(failed, Failure)
    assert failed.kind == "unavailable"
    assert failed.message.startswith("The wall's twin")
    assert folders.calls() == []


def test_a_profile_that_cannot_be_written_stops_the_wall(folders: Folders) -> None:
    wall = SeatbeltExecutor(
        str(folders.work),
        str(folders.scratch),
        str(folders.state),
        (),
        SystemClock(),
        CodingWall((), None, str(folders.state.parent / "no-such" / "w1")),
    )
    failed = asyncio.run(wall.run(command(folders.work, "/usr/bin/true")))
    assert isinstance(failed, Failure)
    assert failed.kind == "unavailable"
    assert failed.message.startswith("The wall's profile could not be written to")
    assert folders.calls() == []


def test_a_wall_with_no_coding_rules_keeps_its_profile_on_the_command_line(
    folders: Folders,
) -> None:
    ended = asyncio.run(folders.executor().run(command(folders.work, "/usr/bin/true")))
    assert not isinstance(ended, Failure), ended
    assert folders.calls()[-1][0] == "-p"


def test_the_paths_closed_to_one_command_are_closed_last_and_named_nowhere(
    folders: Folders,
) -> None:
    work = os.path.realpath(folders.work)
    wall = folders.executor()
    open_to_it = command(folders.work, "/usr/bin/true")
    closed = dataclasses.replace(
        open_to_it, closed=(f'{work}/shop/a "b".md', f"{work}/yard")
    )
    before = wall.wall()
    for each in (closed, open_to_it):
        assert not isinstance(asyncio.run(wall.run(each)), Failure)
    text, plain = (call[1] for call in folders.calls()[-2:])
    assert text == (
        f"{plain}\n(deny file-read* file-write*\n"
        f'  (subpath "{work}/shop/a \\"b\\".md")\n'
        f'  (subpath "{work}/yard"))\n'
        f'(deny file-write-unlink (literal "{work}/shop"))'
    )
    assert wall.wall() == before


def test_a_command_with_git_shut_gets_that_rule_last(folders: Folders) -> None:
    open_to_it = command(folders.work, "/usr/bin/true")
    work = os.path.realpath(folders.work)
    shut = dataclasses.replace(open_to_it, git_shut=True)
    both = dataclasses.replace(shut, closed=(f"{work}/yard",))
    wall = folders.executor()
    for each in (open_to_it, shut, both):
        assert not isinstance(asyncio.run(wall.run(each)), Failure)
    plain, alone, together = (call[1] for call in folders.calls()[-3:])
    rule = '(deny file-write* file-link (regex #"/\\.[gG][iI][tT](/|$)"))'
    assert alone == f"{plain}\n{rule}"
    assert together == (
        f'{plain}\n(deny file-read* file-write*\n  (subpath "{work}/yard"))\n{rule}'
    )


def test_a_held_path_can_be_read_and_neither_changed_nor_moved(
    folders: Folders,
) -> None:
    open_to_it = command(folders.work, "/usr/bin/true")
    work = os.path.realpath(folders.work)
    held = dataclasses.replace(open_to_it, held=(f"{work}/shop/big.bin",))
    wall = folders.executor()
    for each in (open_to_it, held):
        assert not isinstance(asyncio.run(wall.run(each)), Failure)
    plain, text = (call[1] for call in folders.calls()[-2:])
    assert text == (
        f'{plain}\n(deny file-write* file-link\n  (subpath "{work}/shop/big.bin"))\n'
        f'(deny file-write-unlink (literal "{work}/shop"))'
    )


@pytest.mark.parametrize(
    "held_to", [{"closed": ("/a",)}, {"held": ("/a",)}, {"git_shut": True}]
)
def test_a_coding_wall_closes_nothing_to_one_command(
    folders: Folders, held_to: dict[str, Any]
) -> None:
    closed = dataclasses.replace(command(folders.work, "/usr/bin/true"), **held_to)
    failed = asyncio.run(coding_executor(folders, ()).run(closed))
    assert isinstance(failed, Failure) and failed.kind == "invalid_input"
    assert folders.calls() == []

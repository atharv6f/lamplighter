"""The stage's git: every door it closes, and how a call that cannot end ends."""

import asyncio
import json
import os
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

from lamplighter.adapters import own_process, stage_git
from lamplighter.adapters.own_process import ProcessEnd
from lamplighter.adapters.stage_git import (
    EMPTY_TREE,
    OPTIONS,
    StageGit,
)
from lamplighter.ports import Failure
from tests.child_env import given_env
from tests.contract.workspaces import GIT

# A stand-in for git that writes down its arguments and environment.
RECORDER = """#!{python}
import json, os, sys
with open({log!r}, "w") as log:
    json.dump({{"argv": sys.argv[1:], "env": dict(os.environ)}}, log)
"""


def recorder(tmp_path: Path) -> tuple[StageGit, Path]:
    log = tmp_path / "call.json"
    program = tmp_path / "git"
    program.write_text(RECORDER.format(python=sys.executable, log=str(log)))
    program.chmod(stat.S_IRWXU)
    git = StageGit(str(program), str(tmp_path / "home"), "/usr/bin:/bin", "StageTest")
    return git, log


def test_every_call_closes_each_door_and_reads_none_of_your_config(
    tmp_path: Path,
) -> None:
    git, log = recorder(tmp_path)
    ended = asyncio.run(git.run("/stage.git", ["status"]))
    assert isinstance(ended, ProcessEnd) and ended.code == 0
    call = json.loads(log.read_text())
    assert call["argv"] == [
        "--git-dir=/stage.git",
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "core.fsmonitor=false",
        "-c",
        "core.attributesFile=/dev/null",
        "-c",
        f"attr.tree={EMPTY_TREE}",
        "-c",
        "protocol.allow=never",
        "-c",
        "protocol.file.allow=always",
        "status",
    ]
    # Nothing of the harness's own environment comes through.
    given = given_env(call["env"])
    assert {k: v for k, v in given.items() if k not in ("PWD", "SHLVL", "_")} == {
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_ATTR_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "HOME": str(tmp_path / "home"),
        "LC_ALL": "C",
        "PATH": "/usr/bin:/bin",
    }


def test_the_empty_tree_is_the_one_git_names() -> None:
    made = subprocess.run(
        [GIT, "hash-object", "-t", "tree", "--stdin"],
        input=b"",
        capture_output=True,
        check=True,
    )
    assert made.stdout.decode().strip() == EMPTY_TREE


def test_a_call_that_sets_an_option_of_its_own_is_refused(tmp_path: Path) -> None:
    git, log = recorder(tmp_path)
    with pytest.raises(ValueError):
        asyncio.run(git.run("/stage.git", ["-c", "core.hooksPath=hooks", "status"]))
    assert not log.exists()


def test_a_url_of_the_network_is_refused_without_a_try(tmp_path: Path) -> None:
    git = StageGit(GIT, str(tmp_path), "/usr/bin:/bin", "StageTest")
    stage = str(tmp_path / "stage.git")
    subprocess.run([GIT, "init", "-q", "--bare", stage], check=True)
    ended = asyncio.run(
        git.run(stage, ["fetch", "https://example.invalid/shop.git", "main"])
    )
    assert isinstance(ended, ProcessEnd) and ended.code != 0
    assert "transport 'https' not allowed" in ended.error_line()


def test_a_git_that_is_not_there_is_unavailable(tmp_path: Path) -> None:
    git = StageGit(
        str(tmp_path / "no-git"), str(tmp_path), "/usr/bin:/bin", "StageTest"
    )
    ended = asyncio.run(git.run(str(tmp_path), ["status"]))
    assert isinstance(ended, Failure) and ended.kind == "unavailable"
    # The failure names the adapter that ran git.
    assert ended.source == "StageTest"
    assert ended.message.startswith("git status could not be started")


def test_a_call_past_its_time_is_killed_and_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    program = tmp_path / "git"
    child = tmp_path / "child"
    # A child of its own, which only a kill of the whole group reaches.
    program.write_text(f"#!/bin/sh\nsleep 30 &\necho $! > {child}\nsleep 30\n")
    program.chmod(stat.S_IRWXU)
    monkeypatch.setattr(stage_git, "SECONDS", 0.5)
    git = StageGit(str(program), str(tmp_path), "/usr/bin:/bin", "StageTest")
    ended = asyncio.run(asyncio.wait_for(git.run(str(tmp_path), ["fetch"]), 10))
    assert isinstance(ended, Failure) and ended.kind == "unavailable"
    assert ended.message == "git fetch ran past 0.5 seconds."
    assert not alive(int(child.read_text()))


def test_a_stopped_git_is_asked_to_end_before_it_is_killed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    program = tmp_path / "git"
    asked = tmp_path / "asked"
    # As git does: on the signal, its lock files are removed, then it ends.
    program.write_text(
        f"#!/bin/sh\ntrap 'touch {asked}; exit 1' TERM\nsleep 30 &\nwait\n"
    )
    program.chmod(stat.S_IRWXU)
    monkeypatch.setattr(stage_git, "SECONDS", 0.5)
    git = StageGit(str(program), str(tmp_path), "/usr/bin:/bin", "StageTest")
    ended = asyncio.run(asyncio.wait_for(git.run(str(tmp_path), ["fetch"]), 10))
    assert isinstance(ended, Failure) and ended.kind == "unavailable"
    assert asked.exists()


def test_a_git_that_will_not_end_is_killed_after_the_grace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    program = tmp_path / "git"
    child = tmp_path / "child"
    program.write_text(
        f"#!/bin/sh\ntrap '' TERM\nsleep 30 &\necho $! > {child}\nwait\nwait\n"
    )
    program.chmod(stat.S_IRWXU)
    monkeypatch.setattr(stage_git, "SECONDS", 0.5)
    monkeypatch.setattr(own_process, "GRACE_SECONDS", 0.5)
    git = StageGit(str(program), str(tmp_path), "/usr/bin:/bin", "StageTest")
    started = time.monotonic()
    ended = asyncio.run(asyncio.wait_for(git.run(str(tmp_path), ["fetch"]), 10))
    assert isinstance(ended, Failure) and ended.kind == "unavailable"
    assert time.monotonic() - started < 5
    assert not alive(int(child.read_text()))


def test_a_cancelled_call_stops_git(
    tmp_path: Path,
) -> None:
    program = tmp_path / "git"
    child = tmp_path / "child"
    program.write_text(f"#!/bin/sh\nsleep 30 &\necho $! > {child}\nwait\n")
    program.chmod(stat.S_IRWXU)
    git = StageGit(str(program), str(tmp_path), "/usr/bin:/bin", "StageTest")

    async def cancel_once_started() -> None:
        call = asyncio.ensure_future(git.run(str(tmp_path), ["fetch"]))
        while not child.exists() or not child.read_text().strip():
            await asyncio.sleep(0.02)
        call.cancel()
        with pytest.raises(asyncio.CancelledError):
            await call

    asyncio.run(asyncio.wait_for(cancel_once_started(), 10))
    assert not alive(int(child.read_text()))


def test_a_cancel_during_the_stop_goes_on_only_once_git_is_killed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    program = tmp_path / "git"
    child = tmp_path / "child"
    # Deaf to the request to end, so the stop waits out its grace.
    program.write_text(
        f"#!/bin/sh\ntrap '' TERM\nsleep 30 &\necho $! > {child}\nwait\nwait\n"
    )
    program.chmod(stat.S_IRWXU)
    monkeypatch.setattr(stage_git, "SECONDS", 0.2)
    monkeypatch.setattr(own_process, "GRACE_SECONDS", 1)
    git = StageGit(str(program), str(tmp_path), "/usr/bin:/bin", "StageTest")
    gone_at_cancel: list[bool] = []

    async def cancel_during_the_grace() -> None:
        call = asyncio.ensure_future(git.run(str(tmp_path), ["fetch"]))
        await asyncio.sleep(0.6)
        call.cancel()
        with pytest.raises(asyncio.CancelledError):
            await call
        gone_at_cancel.append(not alive(int(child.read_text()), within=0.3))

    asyncio.run(asyncio.wait_for(cancel_during_the_grace(), 10))
    assert gone_at_cancel == [True]


def alive(pid: int, within: float = 2) -> bool:
    """Say whether `pid` still runs, waiting a little for a kill to land."""
    deadline = time.monotonic() + within
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        # A killed child of a dead parent is a zombie until init reaps it.
        # Its status file can go between the check above and this read,
        # once it is reaped: then it is gone too.
        try:
            if "zombie" in Path(f"/proc/{pid}/status").read_text():
                return False
        except (FileNotFoundError, ProcessLookupError):
            return False
        time.sleep(0.05)
    return True


def test_an_error_line_is_the_first_line_git_wrote() -> None:
    assert ProcessEnd(1, b"", b"fatal: one\nhint: two\n").error_line() == "fatal: one"
    assert ProcessEnd(3, b"", b"").error_line() == "it exited with 3"


def test_the_options_are_set_in_pairs() -> None:
    assert OPTIONS[::2] == ("-c",) * (len(OPTIONS) // 2)

"""A Docker command runs by its path, with only the fixed environment, and ends."""

import asyncio
import os
import sys
from pathlib import Path

import pytest

from lamplighter.adapters.browser.docker_runner import DockerResult, DockerRunner
from lamplighter.adapters.system_clock import SystemClock
from tests.child_env import given_env
from tests.fake_docker import calls, environments, fake_docker

# A program that notes its process id, then waits far past any limit.
_WAITER = """#!{python}
import os, sys, time
with open(os.path.join(os.environ["HOME"], "pid"), "w") as note:
    note.write(str(os.getpid()))
time.sleep(600)
"""


def waiter(home: Path, limit_seconds: float) -> DockerRunner:
    program = home / "docker"
    program.write_text(_WAITER.format(python=sys.executable))
    program.chmod(0o755)
    return DockerRunner(str(program), str(home), SystemClock(), limit_seconds)


def gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


async def pid_of(home: Path) -> int:
    for _ in range(200):
        note = home / "pid"
        if note.exists() and note.read_text():
            return int(note.read_text())
        await asyncio.sleep(0.01)
    raise AssertionError("the program never started")


def test_a_command_gets_its_words_and_only_the_fixed_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MADE_UP_KEY", "not-for-docker")
    docker = fake_docker(tmp_path, [(["ps"], 0, "a\tb\n")])
    result = asyncio.run(docker.run(["ps", "-a", "--format", "{{.Names}}"]))
    assert result == DockerResult(0, "a\tb\n", "")
    assert result.ok
    assert calls(tmp_path) == [["ps", "-a", "--format", "{{.Names}}"]]
    assert [given_env(env) for env in environments(tmp_path)] == [
        {"HOME": str(tmp_path), "PATH": "/usr/local/bin:/usr/bin:/bin", "LC_ALL": "C"}
    ]
    assert docker.env == given_env(environments(tmp_path)[0])


def test_a_command_that_fails_gives_its_exit_code_and_its_error(
    tmp_path: Path,
) -> None:
    docker = fake_docker(tmp_path, [(["network"], 1, "")])
    result = asyncio.run(docker.run(["network", "rm", "-f", "lamp-r-made-up"]))
    assert result == DockerResult(1, "", "made-up error")
    assert not result.ok


def test_a_docker_that_cannot_be_started_is_a_value(tmp_path: Path) -> None:
    missing = DockerRunner(str(tmp_path / "nothing"), str(tmp_path), SystemClock(), 20)
    result = asyncio.run(missing.run(["ps"]))
    assert result.exit_code is None and not result.ok
    assert result.error.startswith("docker could not be started: ")


def test_a_command_past_its_limit_is_killed(tmp_path: Path) -> None:
    docker = waiter(tmp_path, 0.5)

    async def run() -> tuple[DockerResult, int]:
        # The program would wait ten minutes, so an end within ten seconds
        # is the kill's.
        async with asyncio.timeout(10):
            result = await docker.run(["ps"])
        return result, await pid_of(tmp_path)

    result, pid = asyncio.run(run())
    assert result == DockerResult(None, "", "docker ran out of its 0.5 seconds")
    assert gone(pid)


def test_a_cancel_kills_the_command_and_goes_on_up(tmp_path: Path) -> None:
    docker = waiter(tmp_path, 60)

    async def run() -> int:
        task = asyncio.ensure_future(docker.run(["ps"]))
        pid = await pid_of(tmp_path)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        # The kill is sent at once; the event loop reaps the process.
        for _ in range(200):
            if gone(pid):
                break
            await asyncio.sleep(0.01)
        return pid

    assert gone(asyncio.run(run()))


def test_a_started_command_talks_through_its_pipes_with_the_fixed_environment(
    tmp_path: Path,
) -> None:
    docker = fake_docker(tmp_path, [(["run"], 0, "made-up line\n")])

    async def run() -> bytes:
        process = await docker.start(["run", "-i", "made-up"])
        assert process is not None and process.stdout is not None
        line = await process.stdout.readline()
        assert await process.wait() == 0
        return line

    assert asyncio.run(run()) == b"made-up line\n"
    assert calls(tmp_path) == [["run", "-i", "made-up"]]
    assert environments(tmp_path)[0]["PATH"] == "/usr/local/bin:/usr/bin:/bin"


def test_a_docker_that_cannot_be_started_starts_nothing(tmp_path: Path) -> None:
    missing = DockerRunner(str(tmp_path / "nothing"), str(tmp_path), SystemClock(), 20)
    assert asyncio.run(missing.start(["run"])) is None

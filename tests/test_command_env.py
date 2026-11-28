"""No command a tool runs gets any form of a value in the harness's environment."""

import asyncio
import os
from pathlib import Path

import pytest

from lamplighter.adapters import FakeExecutor
from lamplighter.adapters.redacting import Redaction
from lamplighter.ports import Command, ExecResult, Failure, JsonObject, Secret
from tests.builtin_kit import made, tools_on

MARKER = "made-up-env-marker-3e9a1c7f50b2d846ac1e"
# Each tool that runs a command, with arguments that run one.
CALLS: dict[str, JsonObject] = {
    "shell": {"command": "/usr/bin/env"},
    "read_only_shell": {"command": "/usr/bin/env"},
    "search_files": {"pattern": "tea"},
}
ANSWER = ExecResult(
    exit_code=0,
    signal=None,
    output=b"",
    overflowed=False,
    timed_out=False,
    cancelled=False,
)


@pytest.fixture
def work(tmp_path: Path) -> Path:
    folder = tmp_path / "work"
    folder.mkdir()
    (folder / "notes.txt").write_text("tea\n")
    return folder.resolve()


@pytest.fixture
def marked(monkeypatch: pytest.MonkeyPatch) -> None:
    """Put the marker in the harness's environment under every name it has."""
    for name in [*os.environ, "ANTHROPIC_API_KEY", "LAMPLIGHTER_MADE_UP"]:
        monkeypatch.setenv(name, MARKER)


def forms() -> Redaction:
    return Redaction((Secret("anthropic", MARKER),), lambda store, name: None)


def env_text(command: Command) -> bytes:
    return "\n".join(f"{k}={v}" for k, v in command.env.items()).encode()


@pytest.mark.usefixtures("marked")
@pytest.mark.parametrize("tool", list(CALLS))
def test_no_command_is_given_the_marker(work: Path, tool: str) -> None:
    fake = FakeExecutor(work, lambda command: ANSWER)
    tools = tools_on(work, executor=fake)
    # `shell` is a change, so it is planned and then applied.
    if tool == "shell":
        result = made(tools, tool, **CALLS[tool])
    else:
        result = asyncio.run(tools.call(tool, CALLS[tool]))
    assert not isinstance(result, Failure), result
    assert fake.commands, tool
    for command in fake.commands:
        assert not forms().has_hit(env_text(command)), command.env
        assert not forms().has_hit(" ".join(command.argv).encode())


@pytest.mark.usefixtures("marked")
def test_a_command_that_prints_its_environment_prints_no_form_of_it(
    work: Path,
) -> None:
    result = made(tools_on(work), "shell", **CALLS["shell"])
    assert not isinstance(result, Failure), result
    assert "PATH=" in result.text
    assert not forms().has_hit(result.text.encode()), result.text

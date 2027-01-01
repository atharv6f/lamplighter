"""read_only_shell: one shell line run as a read, where nothing can be written."""

import asyncio
from pathlib import Path

import pytest

from lamplighter.adapters import FakeExecutor
from lamplighter.ports import (
    Command,
    ExecResult,
    Failure,
    JsonObject,
    ToolEntry,
    ToolResult,
)
from tests.builtin_kit import tools_on

MB8 = 8_388_608
SHELL_TEXT = (
    "Run one bash command line in the work folder, in a sandbox: it can write"
    " only in the work folder, and has no network. A call that uses git to"
    " change something waits for the person's yes. To look without changing"
    " anything use read_only_shell. Gives a status line and the output of"
    " both streams. Nothing is kept between calls: no folder change, no"
    " variable and no background process. timeout_s is the time limit, 120"
    " seconds when left out."
)
READ_ONLY_TEXT = (
    "Run one bash command line in the work folder, in a sandbox that can read"
    " but never write: every write fails, and there is no network. Use it to"
    " look: list, search, read, or run a check that writes nothing. Gives a"
    " status line and the output of both streams. Nothing is kept between"
    " calls. timeout_s is the time limit, 120 seconds when left out."
)


@pytest.fixture
def work(tmp_path: Path) -> Path:
    folder = tmp_path / "work"
    folder.mkdir()
    return folder.resolve()


def entries(work: Path) -> dict[str, ToolEntry]:
    return {entry.spec.name: entry for entry in tools_on(work).list_tools()}


def on_fake(
    work: Path, answer: ExecResult | Failure, given: JsonObject
) -> tuple[ToolResult | Failure, list[Command]]:
    fake = FakeExecutor(work, lambda command: answer)
    tools = tools_on(work, executor=fake)
    return asyncio.run(tools.call("read_only_shell", given)), fake.commands


def test_both_descriptions_are_the_pinned_texts(work: Path) -> None:
    found = entries(work)
    assert found["shell"].spec.description == SHELL_TEXT
    assert found["read_only_shell"].spec.description == READ_ONLY_TEXT


def test_it_is_a_read_that_taints_with_the_arguments_of_shell(work: Path) -> None:
    found = entries(work)
    entry = found["read_only_shell"]
    assert entry.action_class == "read"
    assert (entry.taints, entry.outward, entry.outside) == (True, False, False)
    assert entry.spec.arguments_schema == found["shell"].spec.arguments_schema
    assert entry.output_cap == found["shell"].output_cap


def test_the_line_runs_in_bash_in_the_work_folder_under_read_only(work: Path) -> None:
    done = ExecResult(0, None, b"a.txt\n", False, False, False)
    result, commands = on_fake(work, done, {"command": "ls", "timeout_s": 7})
    assert result == ToolResult("[exit code 0]\na.txt\n", False, "none")
    (command,) = commands
    assert command == Command(
        argv=("/bin/bash", "-c", "ls"),
        cwd=str(work),
        env=command.env,
        profile="read_only",
        wall_ms=7_000,
        capture_bytes=MB8,
    )


def test_it_sees_the_same_variables_as_shell(work: Path) -> None:
    done = ExecResult(0, None, b"", False, False, False)
    fake = FakeExecutor(work, lambda command: done)
    tools = tools_on(work, executor=fake)
    given: JsonObject = {"command": "true"}
    asyncio.run(tools.call("read_only_shell", given))
    plan = asyncio.run(tools.plan("shell", given))
    assert not isinstance(plan, ToolResult | Failure)
    asyncio.run(tools.apply("shell", given, plan))
    looked, changed = fake.commands
    assert looked.env == changed.env
    assert (looked.profile, changed.profile) == ("read_only", "workspace_write")


def test_a_failed_line_is_an_error_that_changed_nothing(work: Path) -> None:
    timed_out = ExecResult(None, 9, b"", False, True, False)
    result, _ = on_fake(work, timed_out, {"command": "sleep 9", "timeout_s": 1})
    assert result == ToolResult(
        "[timed out after 1 seconds and was killed]\n(no output)", True, "none"
    )


def test_bad_arguments_name_this_tool_and_run_nothing(work: Path) -> None:
    done = ExecResult(0, None, b"", False, False, False)
    result, commands = on_fake(work, done, {"command": "ls", "timeout_s": 601})
    assert result == ToolResult(
        "read_only_shell needs a command, and a timeout_s from 1 to 600.",
        True,
        "none",
    )
    assert commands == []


def test_a_failure_of_the_executor_is_passed_on(work: Path) -> None:
    gone = Failure(kind="unavailable", effect="none", message="No wall.", source="t")
    result, _ = on_fake(work, gone, {"command": "ls"})
    assert result == gone


def test_it_has_no_plan(work: Path) -> None:
    planned = asyncio.run(tools_on(work).plan("read_only_shell", {"command": "ls"}))
    assert isinstance(planned, Failure)
    assert (planned.kind, planned.effect) == ("invalid_input", "none")

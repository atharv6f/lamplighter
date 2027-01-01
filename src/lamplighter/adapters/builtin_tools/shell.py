"""The two shell tools: one bash command line, run in the work folder behind the wall.

`shell` may write in the work folder. `read_only_shell` runs the same way
under the profile that can write nothing, so it is a read.
"""

import asyncio
from dataclasses import replace

from lamplighter.adapters.builtin_tools.settings import (
    ToolSettings,
    closed_paths,
    command_env,
)
from lamplighter.adapters.builtin_tools.tree_copy import FolderCopies
from lamplighter.ports import (
    UNDO_ONLY,
    Command,
    ExecResult,
    Executor,
    Failure,
    JsonObject,
    Plan,
    Profile,
    ToolEffect,
    ToolResult,
    ToolSpec,
)

CAPTURE_BYTES = 8_388_608
NOT_STARTED = "[stopped before it started, so nothing ran]"
MOST_COMMAND_CHARS = 100_000


def shell_spec(settings: ToolSettings) -> ToolSpec:
    """Give the spec of `shell`, whose longest time limit comes from the settings."""
    return _spec(
        "shell",
        "Run one bash command line in the work folder, in a sandbox: it can"
        " write only in the work folder, and has no network. A call that uses git"
        " to change something waits for the person's yes. To look without"
        " changing anything use read_only_shell. Gives a status line and the"
        " output of both streams. Nothing is kept between calls: no folder"
        " change, no variable and no background process. timeout_s is the time"
        f" limit, {settings.shell_default_seconds} seconds when left out.",
        settings,
    )


def read_only_shell_spec(settings: ToolSettings) -> ToolSpec:
    """Give the spec of `read_only_shell`, with the same time limits as `shell`."""
    return _spec(
        "read_only_shell",
        "Run one bash command line in the work folder, in a sandbox that can"
        " read but never write: every write fails, and there is no network."
        " Use it to look: list, search, read, or run a check that writes"
        " nothing. Gives a status line and the output of both streams. Nothing"
        " is kept between calls. timeout_s is the time limit,"
        f" {settings.shell_default_seconds} seconds when left out.",
        settings,
    )


def _spec(name: str, description: str, settings: ToolSettings) -> ToolSpec:
    return ToolSpec(
        name=name,
        description=description,
        arguments_schema={
            "type": "object",
            "properties": {
                "command": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": MOST_COMMAND_CHARS,
                },
                "timeout_s": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": settings.shell_max_seconds,
                },
            },
            "required": ["command"],
            "additionalProperties": False,
        },
    )


# Nothing can check what a command did. Its undo recipe is known only after
# it ran, from the copy taken right before it.
SHELL_PLAN = Plan(target=".", probe=None, undo=None)
# Said of a command held to what can be undone, before that copy is taken.
_COPY_FITS: JsonObject = {"kind": "copy_fits", "v": 1}
# The wall gets a rule for each file held, so there is a most.
MOST_HELD = 200
NO_COPY_TAKEN = ToolResult(
    "The command was not run. The person was not asked about it, and the work folder"
    " holds more than can be copied first, so what a command changed could not be put"
    " back. Use the file tools, or leave it out and say so in your reply.",
    True,
    "none",
)


async def plan_shell(arguments: JsonObject, copies: FolderCopies | None) -> Plan:
    """Give the plan of a command, which has an undo only for one held to it.

    It looks at how much the folder holds, and copies nothing yet.
    """
    if arguments.get(UNDO_ONLY) is not True or copies is None:
        return SHELL_PLAN
    return replace(SHELL_PLAN, undo=_COPY_FITS) if await copies.fits() else SHELL_PLAN


async def run_shell(
    settings: ToolSettings,
    executor: Executor,
    arguments: JsonObject,
    copies: FolderCopies | None,
) -> ToolResult | Failure:
    """Run the command line where it may write, and give its status line and output.

    A cancel reaches the Executor, which kills the command and gives what it
    printed so far, so a stop still answers with a result. A command may
    have changed something, whatever its ending, so the effect is "done".

    With `copies`, the work folder is copied right before the command, and
    the result's undo is the recipe made from that copy. A stopped command
    gets no recipe, as what it left is not known to be its end. A cancel
    during either copy still answers with the true result: during the
    first nothing ran, and during the second the command's result stands.

    A command held to what can be undone needs that copy. It can change neither a
    file that the copy could not keep nor a `.git`, where git keeps what it runs.
    """
    command = _command("shell", "workspace_write", settings, arguments)
    if isinstance(command, ToolResult):
        return command
    undo_only = arguments.get(UNDO_ONLY) is True
    if copies is None:
        return NO_COPY_TAKEN if undo_only else await _ran(command, "done", executor)
    try:
        before = await copies.before()
    except asyncio.CancelledError:
        return ToolResult(NOT_STARTED, True, "none")
    if isinstance(before, Failure):
        return before
    if undo_only:
        if before is None or len(before.not_kept) > MOST_HELD:
            return NO_COPY_TAKEN
        command = replace(command, held=before.not_kept, git_shut=True)
    ran = await executor.run(command)
    if isinstance(ran, Failure):
        return ran
    result = _result(ran, command, "done")
    if ran.cancelled:
        return result
    try:
        return replace(result, undo=await copies.recipe(before))
    except asyncio.CancelledError:
        return result


async def run_read_only_shell(
    settings: ToolSettings, executor: Executor, arguments: JsonObject
) -> ToolResult | Failure:
    """Run the command line where it can write nothing, as `run_shell` does.

    The wall refuses every write, so the effect is "none".
    """
    command = _command("read_only_shell", "read_only", settings, arguments)
    if isinstance(command, ToolResult):
        return command
    return await _ran(command, "none", executor)


def _command(
    name: str, profile: Profile, settings: ToolSettings, arguments: JsonObject
) -> Command | ToolResult:
    """Give the command the arguments ask for, or the error for the model."""
    line = arguments.get("command")
    seconds = arguments.get("timeout_s", settings.shell_default_seconds)
    if not (
        isinstance(line, str)
        and line
        and type(seconds) is int
        and 1 <= seconds <= settings.shell_max_seconds
    ):
        return ToolResult(
            f"{name} needs a command, and a timeout_s from 1 to"
            f" {settings.shell_max_seconds}.",
            True,
            "none",
        )
    return Command(
        argv=("/bin/bash", "-c", line),
        cwd=settings.work_dir,
        env=command_env(settings),
        profile=profile,
        wall_ms=seconds * 1000,
        capture_bytes=CAPTURE_BYTES,
        closed=closed_paths(arguments),
    )


async def _ran(
    command: Command, effect: ToolEffect, executor: Executor
) -> ToolResult | Failure:
    ran = await executor.run(command)
    if isinstance(ran, Failure):
        # Nothing was started.
        return ran
    return _result(ran, command, effect)


def _result(ran: ExecResult, command: Command, effect: ToolEffect) -> ToolResult:
    status, is_error = _status(ran, command.wall_ms // 1000)
    output = ran.output.decode("utf-8", errors="replace") or "(no output)"
    return ToolResult(f"{status}\n{output}", is_error, effect)


def _status(ran: ExecResult, seconds: int) -> tuple[str, bool]:
    # The first row that fits is the one used.
    if ran.cancelled:
        return "[stopped before it ended, and was killed]", True
    if ran.timed_out:
        return f"[timed out after {seconds} seconds and was killed]", True
    if ran.overflowed and ran.signal is not None:
        return f"[stopped at {CAPTURE_BYTES} bytes of output and was killed]", True
    if ran.overflowed:
        return (
            f"[exit code {ran.exit_code}, and the output after {CAPTURE_BYTES}"
            " bytes was left out]",
            ran.exit_code != 0,
        )
    if ran.signal is not None:
        return f"[killed by signal {ran.signal}]", True
    return f"[exit code {ran.exit_code}]", ran.exit_code != 0

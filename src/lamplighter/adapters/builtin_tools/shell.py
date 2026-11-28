"""The two shell tools: one bash command line, run in the work folder behind the wall.

`shell` may write in the work folder. `read_only_shell` runs the same way
under the profile that can write nothing, so it is a read.
"""

from lamplighter.adapters.builtin_tools.settings import ToolSettings, command_env
from lamplighter.ports import (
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
MOST_COMMAND_CHARS = 100_000


def shell_spec(settings: ToolSettings) -> ToolSpec:
    """Give the spec of `shell`, whose longest time limit comes from the settings."""
    return _spec(
        "shell",
        "Run one bash command line in the work folder, in a sandbox: it can"
        " write only in the work folder, and has no network. Each call waits"
        " for the person's yes unless a rule allows it, so to look without"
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


# Nothing can check what a command did, and nothing can undo it.
SHELL_PLAN = Plan(target=".", probe=None, undo=None)


async def run_shell(
    settings: ToolSettings, executor: Executor, arguments: JsonObject
) -> ToolResult | Failure:
    """Run the command line where it may write, and give its status line and output.

    A cancel reaches the Executor, which kills the command and gives what it
    printed so far, so a stop still answers with a result. A command may
    have changed something, whatever its ending, so the effect is "done".
    """
    return await _run_line(
        "shell", "workspace_write", "done", settings, executor, arguments
    )


async def run_read_only_shell(
    settings: ToolSettings, executor: Executor, arguments: JsonObject
) -> ToolResult | Failure:
    """Run the command line where it can write nothing, as `run_shell` does.

    The wall refuses every write, so the effect is "none".
    """
    return await _run_line(
        "read_only_shell", "read_only", "none", settings, executor, arguments
    )


async def _run_line(
    name: str,
    profile: Profile,
    effect: ToolEffect,
    settings: ToolSettings,
    executor: Executor,
    arguments: JsonObject,
) -> ToolResult | Failure:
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
    ran = await executor.run(
        Command(
            argv=("/bin/bash", "-c", line),
            cwd=settings.work_dir,
            env=command_env(settings),
            profile=profile,
            wall_ms=seconds * 1000,
            capture_bytes=CAPTURE_BYTES,
        )
    )
    if isinstance(ran, Failure):
        # Nothing was started.
        return ran
    status, is_error = _status(ran, seconds)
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

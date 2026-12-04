"""The observers that show one line before each model call and each tool call."""

from collections.abc import Awaitable, Callable

from lamplighter.core import ModelCallStarted, Observers, ToolCallStarted


def progress_lines(show_line: Callable[[str], None]) -> Observers:
    """Give observers that print `[model call N]` and `[tool NAME]`."""

    async def shown(session_id: str, text: str) -> None:
        del session_id
        show_line(text)

    return session_progress_lines(shown)


def session_progress_lines(show: Callable[[str, str], Awaitable[None]]) -> Observers:
    """Give observers that show the same lines, each with the session it is of.

    The service runs every session, so it shows each line at the terminal
    attached to that session, if there is one.
    """

    async def model_call(started: ModelCallStarted) -> None:
        await show(started.session_id, f"[model call {started.step}]")

    async def tool_call(started: ToolCallStarted) -> None:
        await show(started.session_id, f"[tool {started.call.name}]")

    return Observers(before_model=(model_call,), before_tool=(tool_call,))

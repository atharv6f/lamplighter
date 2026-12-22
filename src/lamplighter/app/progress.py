"""The observers that show a line before each model call and each tool call."""

from collections.abc import Callable

from lamplighter.core import ModelCallStarted, Observers, ToolCallEnded, ToolCallStarted


def progress_lines(show_line: Callable[[str], None]) -> Observers:
    """Give observers that print `[model call N]` and `[tool NAME]`.

    A tool call that fails gets `[tool NAME failed]` once its result is saved.
    """

    async def model_call(started: ModelCallStarted) -> None:
        show_line(f"[model call {started.step}]")

    async def tool_call(started: ToolCallStarted) -> None:
        show_line(f"[tool {started.call.name}]")

    async def tool_ended(ended: ToolCallEnded) -> None:
        # The model reads why and may try again, so without this line the
        # chat looks as if every call worked.
        if ended.result.is_error:
            show_line(f"[tool {ended.call.name} failed]")

    return Observers(
        before_model=(model_call,), before_tool=(tool_call,), after_tool=(tool_ended,)
    )
